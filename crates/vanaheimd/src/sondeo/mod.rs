//! Sondeo local: si midgard, nidavellir, Nornas e internet responden, visto desde el Pi (T-011; las reglas están en
//! ADR-0006, punto 6). No depende de nada de midgard, para poder decir que midgard ha caído.

mod dns;
mod ping;

use std::net::{Ipv4Addr, SocketAddr, SocketAddrV4, TcpStream};
use std::thread;
use std::time::{Duration, Instant};

use dominio::sondeo::{Estado, Histeresis};

use crate::configuracion::Conf;
use crate::{Comun, bloquear, registrar};

/// De inicio a inicio.
const CICLO: Duration = Duration::from_secs(10);
/// Para cada sondeo.
const PLAZO: Duration = Duration::from_secs(2);
/// Hasta cuándo vale el último sondeo de un destino. Un ciclo dura 12 s como mucho: solo se pasa si el sondeo se bloquea.
const VIGENCIA: Duration = Duration::from_secs(30);
/// La etiqueta `destino` de las métricas y del registro.
const DESTINOS: [&str; 6] = [
    "midgard",
    "nidavellir",
    "dns_midgard",
    "nornas",
    "internet_1",
    "internet_2",
];

/// A quién se llama y cómo.
#[derive(Clone, PartialEq, Eq)]
enum Objetivo {
    Ping(Ipv4Addr),
    Dns { servidor: Ipv4Addr, nombre: String },
    Tcp(SocketAddrV4),
}

impl Objetivo {
    fn de(destino: &str, conf: &Conf) -> Result<Self, String> {
        match destino {
            "dns_midgard" => Ok(Self::Dns {
                servidor: conf.ipv4("midgard")?,
                nombre: conf.dns_nombre()?,
            }),
            "nornas" => conf.nornas().map(Self::Tcp),
            _ => conf.ipv4(destino).map(Self::Ping),
        }
    }

    /// Lo que tarda en responder, o `None` si no responde bien dentro del plazo.
    fn sondear(&self) -> Option<Duration> {
        let inicio = Instant::now();
        let limite = inicio + PLAZO;
        match self {
            Self::Ping(ip) => ping::responde(*ip, limite)?,
            Self::Dns { servidor, nombre } => dns::responde(*servidor, nombre, limite)?,
            // Solo conectar: ni petición ni token.
            Self::Tcp(servidor) => {
                TcpStream::connect_timeout(&SocketAddr::V4(*servidor), PLAZO).ok()?;
            }
        }
        Some(inicio.elapsed())
    }
}

/// Lo que falta de aquí a `limite`, si queda algo. Los sockets no admiten un plazo de cero.
fn queda(limite: Instant) -> Option<Duration> {
    limite
        .checked_duration_since(Instant::now())
        .filter(|q| !q.is_zero())
}

/// Un número que no se puede adivinar desde la red, para reconocer la respuesta propia.
fn al_azar() -> u64 {
    use std::hash::{BuildHasher, RandomState};
    RandomState::new().hash_one(0)
}

/// Lo que se sabe de los destinos, en el orden de [`DESTINOS`].
pub struct Sondeo([Vigilado; DESTINOS.len()]);

#[derive(Default)]
struct Vigilado {
    objetivo: Option<Objetivo>,
    histeresis: Histeresis,
    /// Del último sondeo; `None` si falló.
    latencia: Option<Duration>,
    /// Cuándo acabó el último sondeo.
    medido: Duration,
}

/// Lo que se publica de un destino.
pub struct Medida {
    pub destino: &'static str,
    /// Tiene a quién llamar en `vanaheimd.conf`.
    pub configurado: bool,
    pub estado: Estado,
    pub latencia: Option<Duration>,
    /// Cuánto hace que respondió por última vez.
    pub ultimo_contacto: Option<Duration>,
}

impl Sondeo {
    /// Sin ningún sondeo todavía, pero sabiendo ya qué destinos están configurados.
    pub fn nuevo() -> Self {
        let mut sondeo = Self(Default::default());
        sondeo.preparar(&objetivos());
        sondeo
    }

    /// Lo que se puede publicar en el instante `ahora`, de los seis. De un dato caducado solo queda el último contacto.
    pub fn medidas(&self, ahora: Duration) -> impl Iterator<Item = Medida> {
        DESTINOS.iter().zip(&self.0).map(move |(destino, v)| {
            let vigente = ahora.saturating_sub(v.medido) <= VIGENCIA;
            Medida {
                destino,
                configurado: v.objetivo.is_some(),
                estado: if vigente {
                    v.histeresis.estado()
                } else {
                    Estado::Desconocido
                },
                latencia: v.latencia.filter(|_| vigente),
                ultimo_contacto: v
                    .histeresis
                    .ultimo_contacto()
                    .map(|c| ahora.saturating_sub(c)),
            }
        })
    }

    /// Olvida lo que se sabía de los destinos cuyo objetivo ha cambiado: era de otra máquina.
    fn preparar(&mut self, objetivos: &Objetivos) {
        for (vigilado, objetivo) in self.0.iter_mut().zip(objetivos) {
            if vigilado.objetivo.as_ref() != objetivo.as_ref().ok() {
                *vigilado = Vigilado {
                    objetivo: objetivo.as_ref().ok().cloned(),
                    ..Vigilado::default()
                };
            }
        }
    }
}

/// A quién se llama en cada destino, o por qué no se puede.
type Objetivos = [Result<Objetivo, String>; DESTINOS.len()];

/// Los que diga ahora mismo la configuración.
fn objetivos() -> Objetivos {
    let conf = Conf::leer();
    DESTINOS.map(|d| Objetivo::de(d, &conf))
}

/// Sondea para siempre.
pub fn servicio(comun: &Comun) -> ! {
    let mut registrados = [""; DESTINOS.len()];
    loop {
        let inicio = Instant::now();
        let objetivos = objetivos();
        bloquear(&comun.sondeo).preparar(&objetivos);
        thread::scope(|s| {
            for (i, objetivo) in objetivos.iter().enumerate() {
                if let Ok(objetivo) = objetivo {
                    s.spawn(move || {
                        let latencia = objetivo.sondear();
                        let v = &mut bloquear(&comun.sondeo).0[i];
                        v.latencia = latencia;
                        v.medido = comun.ahora();
                        v.histeresis.anotar(v.medido, latencia.is_some());
                    });
                }
            }
        });
        for (i, objetivo) in objetivos.iter().enumerate() {
            let estado = bloquear(&comun.sondeo).0[i].histeresis.estado();
            let (estado, detalle) = match (objetivo, estado) {
                (Err(motivo), _) => ("sin_configurar", format!(" · {motivo}")),
                (Ok(_), Estado::Desconocido) => ("desconocido", String::new()),
                (Ok(_), Estado::Arriba) => ("arriba", String::new()),
                (Ok(_), Estado::Caido) => ("caido", String::new()),
            };
            // Solo los cambios, para no gastar la SD.
            if registrados[i] != estado {
                let destino = DESTINOS[i];
                registrar(&format!(
                    "sondeo: destino={destino} estado={estado}{detalle}"
                ));
                registrados[i] = estado;
            }
        }
        thread::sleep(CICLO.saturating_sub(inicio.elapsed()));
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn un_sondeo_bloqueado_deja_de_publicarse() {
        let mut sondeo = Sondeo(Default::default());
        sondeo.0[0].medido = Duration::from_secs(100);
        sondeo.0[0]
            .histeresis
            .anotar(Duration::from_secs(100), true);
        let visto = |t| {
            let mut m = sondeo.medidas(Duration::from_secs(t));
            let m = m.find(|m| m.destino == "midgard").expect("está");
            (m.estado, m.ultimo_contacto.map(|c| c.as_secs()))
        };
        assert_eq!(visto(130), (Estado::Arriba, Some(30)));
        assert_eq!(visto(131), (Estado::Desconocido, Some(31)));
    }
}
