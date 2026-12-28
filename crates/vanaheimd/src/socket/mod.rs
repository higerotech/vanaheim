//! El socket de estado, `/run/vanaheim/estado.sock` (T-012; las reglas están en ADR-0002, puntos 2 y 5): cada sesión de
//! Vör se suscribe y recibe un mensaje cada 5 s. Ninguna puede retrasar a las demás, ni al sondeo, ni al resumen.

mod abrir;
mod mensaje;

use std::collections::BTreeMap;
use std::fmt;
use std::io::{self, ErrorKind, Read};
use std::os::unix::net::{UnixListener, UnixStream};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use ipc::{PETICION_MAXIMA, cuentas};
use rustix::net::sockopt;
use serde::de::{Deserialize, Deserializer, Error, MapAccess, Visitor};

use crate::{Comun, bloquear, registrar};

/// Quien está declarado en este grupo puede entrar; el socket es suyo.
const GRUPO: &str = "vanaheim-lectura";
/// El usuario de la consola.
const CONSOLA: &str = "vor";
/// La etiqueta `origen` de la métrica: el usuario de la consola y los demás.
pub const ORIGENES: [&str; 2] = ["consola", "ssh"];

/// Entre intentos de abrir el socket.
const REINTENTO: Duration = Duration::from_secs(5);
/// Conexiones a la vez de un mismo usuario, suscritas o no.
const POR_USUARIO: u8 = 8;
/// Para suscribirse, desde que conecta.
const PLAZO: Duration = Duration::from_secs(2);
/// De mensaje a mensaje de una sesión.
const CICLO: Duration = Duration::from_secs(5);
/// La cola de envío que se pide para cada sesión; el kernel da el doble. Es la mínima, para que una sesión que no lee se
/// note enseguida y no después de llenar los 200 KB de costumbre.
const COLA: usize = 2304;

/// Las conexiones que hay ahora mismo.
#[derive(Default)]
pub struct Sesiones {
    por_uid: BTreeMap<u32, u8>,
    suscritas: [u32; ORIGENES.len()],
}

impl Sesiones {
    /// Las suscritas, en el orden de [`ORIGENES`].
    pub const fn suscritas(&self) -> [u32; ORIGENES.len()] {
        self.suscritas
    }
}

/// El sitio que ocupa una conexión. Se libera solo, acabe como acabe.
struct Plaza<'a> {
    sesiones: &'a Mutex<Sesiones>,
    uid: u32,
    origen: usize,
    suscrita: bool,
}

impl<'a> Plaza<'a> {
    /// `None` si el usuario ya tiene todas las suyas.
    fn ocupar(sesiones: &'a Mutex<Sesiones>, uid: u32, origen: usize) -> Option<Self> {
        let mut s = bloquear(sesiones);
        let suyas = s.por_uid.entry(uid).or_default();
        if *suyas >= POR_USUARIO {
            return None;
        }
        *suyas += 1;
        Some(Self {
            sesiones,
            uid,
            origen,
            suscrita: false,
        })
    }

    fn suscribir(&mut self) {
        bloquear(self.sesiones).suscritas[self.origen] += 1;
        self.suscrita = true;
    }
}

impl Drop for Plaza<'_> {
    fn drop(&mut self) {
        let mut s = bloquear(self.sesiones);
        if self.suscrita {
            s.suscritas[self.origen] -= 1;
        }
        if let Some(suyas) = s.por_uid.get_mut(&self.uid) {
            *suyas -= 1;
            if *suyas == 0 {
                s.por_uid.remove(&self.uid);
            }
        }
    }
}

/// Sirve para siempre. Si el socket no se puede abrir, lo reintenta; lo demás sigue mientras tanto.
pub fn servicio(comun: &Comun) -> ! {
    let mut avisado = false;
    let socket = loop {
        match abrir::abrir() {
            Ok(s) => break s,
            Err(motivo) => {
                if !avisado {
                    registrar(&format!("socket: estado=sin_socket · {motivo}"));
                    avisado = true;
                }
                thread::sleep(REINTENTO);
            }
        }
    };
    registrar("socket: estado=escuchando");
    aceptar(&socket, comun)
}

/// Un hilo por sesión: como mucho, ocho por cada miembro del grupo. Ni las sesiones ni los rechazos se registran, para
/// que nadie pueda llenar la SD a base de conectar.
fn aceptar(socket: &UnixListener, comun: &Comun) -> ! {
    thread::scope(|s| {
        loop {
            let Ok((cliente, _)) = socket.accept() else {
                thread::sleep(Duration::from_millis(100));
                continue;
            };
            // A quien no puede entrar se le cierra sin explicaciones.
            let Ok(Some(plaza)) = admitir(&cliente, comun) else {
                continue;
            };
            // Si no se puede crear el hilo, la conexión se cierra y la plaza se libera.
            let _ = thread::Builder::new()
                .spawn_scoped(s, move || drop(atender(&cliente, plaza, comun)));
        }
    })
}

/// Solo entran los miembros declarados del grupo, por el uid que da el kernel, y nunca root. Los permisos del socket no
/// bastan: root y quien tenga el grupo por otro camino se los saltan.
fn admitir<'a>(cliente: &UnixStream, comun: &'a Comun) -> io::Result<Option<Plaza<'a>>> {
    let uid = ipc::uid_del_otro(cliente)?;
    let Some(grupo) = cuentas::grupo(GRUPO)?.filter(|_| uid != 0) else {
        return Ok(None);
    };
    for miembro in &grupo.miembros {
        if cuentas::uid(miembro)? == Some(uid) {
            let origen = usize::from(miembro != CONSOLA);
            return Ok(Plaza::ocupar(&comun.sesiones, uid, origen));
        }
    }
    Ok(None)
}

/// Una sesión, de principio a fin. Cualquier error la cierra, y solo a ella.
fn atender(cliente: &UnixStream, mut plaza: Plaza, comun: &Comun) -> io::Result<()> {
    esperar_suscripcion(cliente)?;
    sockopt::set_socket_send_buffer_size(cliente, COLA)?;
    plaza.suscribir();
    let mut siguiente = Instant::now();
    loop {
        mensaje::enviar(cliente, comun)?;
        siguiente += CICLO;
        // Tras una pausa larga del proceso no se envían de golpe los atrasados.
        if siguiente <= Instant::now() {
            siguiente = Instant::now() + CICLO;
        }
        // Una sesión suscrita no tiene nada más que decir: si llega algo, o si se va, se acabó.
        if leer(cliente, &mut [0], siguiente)?.is_some() {
            return Ok(());
        }
    }
}

/// Espera la única petición que se admite: una línea con `{"v":1,"tipo":"suscribir"}` y nada detrás.
fn esperar_suscripcion(cliente: &UnixStream) -> io::Result<()> {
    let limite = Instant::now() + PLAZO;
    let mut peticion = [0; PETICION_MAXIMA];
    let mut n = 0;
    // Solo puede haber un salto de línea, el del final: ni una línea vacía antes ni nada después.
    let linea = loop {
        if let Some(i) = peticion[..n].iter().position(|b| *b == b'\n') {
            if i + 1 == n {
                break &peticion[..i];
            }
            return Err(ErrorKind::InvalidData.into());
        }
        if n == peticion.len() {
            return Err(ErrorKind::InvalidData.into());
        }
        n += match leer(cliente, &mut peticion[n..], limite)? {
            Some(leido) if leido > 0 => leido,
            _ => return Err(ErrorKind::InvalidData.into()),
        };
    };
    let Suscribir = serde_json::from_slice(linea)?;
    Ok(())
}

/// La petición `suscribir` del contrato: esos dos campos con esos valores, una vez cada uno y ninguno más.
struct Suscribir;

impl<'de> Deserialize<'de> for Suscribir {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        struct Campos;

        impl<'de> Visitor<'de> for Campos {
            type Value = Suscribir;

            fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
                f.write_str("una suscripción")
            }

            fn visit_map<A: MapAccess<'de>>(self, mut m: A) -> Result<Suscribir, A::Error> {
                let (mut v, mut tipo) = (None, None);
                while let Some(campo) = m.next_key::<String>()? {
                    match campo.as_str() {
                        "v" if v.is_none() => v = Some(m.next_value::<u64>()?),
                        "tipo" if tipo.is_none() => tipo = Some(m.next_value::<String>()?),
                        _ => return Err(A::Error::custom("campo de más")),
                    }
                }
                if v == Some(1) && tipo.as_deref() == Some("suscribir") {
                    Ok(Suscribir)
                } else {
                    Err(A::Error::custom("no es una suscripción"))
                }
            }
        }

        d.deserialize_map(Campos)
    }
}

/// Lo que llegue antes de `limite`: cuántos bytes (cero si el cliente cerró), o `None` si no llegó nada.
fn leer(
    mut cliente: &UnixStream,
    destino: &mut [u8],
    limite: Instant,
) -> io::Result<Option<usize>> {
    loop {
        let queda = limite.saturating_duration_since(Instant::now());
        if queda.is_zero() {
            return Ok(None);
        }
        cliente.set_read_timeout(Some(queda))?;
        match cliente.read(destino) {
            Ok(n) => return Ok(Some(n)),
            Err(e) => match e.kind() {
                ErrorKind::Interrupted | ErrorKind::WouldBlock | ErrorKind::TimedOut => {}
                _ => return Err(e),
            },
        }
    }
}

#[cfg(test)]
mod pruebas {
    use std::io::Write;

    use super::*;

    #[test]
    fn solo_vale_una_suscripcion_y_nada_mas() {
        let probar = |entrada: &[u8]| {
            let (mut cliente, servidor) = UnixStream::pair().expect("pareja");
            cliente.write_all(entrada).expect("cabe");
            drop(cliente);
            esperar_suscripcion(&servidor).is_ok()
        };
        let suscribir = br#"{"v":1,"tipo":"suscribir"}"#;
        let con = |antes: &[u8], despues: &[u8]| [antes, suscribir, despues].concat();
        assert!(probar(&con(b"", b"\n")));
        assert!(probar(&con(b" ", b" \n")));
        for mala in [
            con(b"", b""),
            con(b"\n", b"\n"),
            con(b"", b"\n\n"),
            con(b"[", b"]\n"),
            con(&[b' '; PETICION_MAXIMA], b"\n"),
            br#"{"v":1,"tipo":"suscribir","mas":0}"#.to_vec(),
            b"{\"v\":true,\"tipo\":\"suscribir\"}\n".to_vec(),
            b"{\"v\":1,\"v\":1,\"tipo\":\"suscribir\"}\n".to_vec(),
            // La clave con la que serde_json marca un RawValue: leída como un Value, valdría por lo que lleva dentro.
            br#"{"$serde_json::private::RawValue":"{\"v\":1,\"tipo\":\"suscribir\"}"}"#
                .iter()
                .chain(b"\n")
                .copied()
                .collect(),
        ] {
            assert!(!probar(&mala), "{}", String::from_utf8_lossy(&mala));
        }
    }

    #[test]
    fn las_plazas_son_por_usuario_y_se_liberan_solas() {
        let sesiones = Mutex::default();
        let mut suyas: Vec<_> = (0..POR_USUARIO)
            .filter_map(|_| Plaza::ocupar(&sesiones, 1000, 1))
            .collect();
        assert_eq!(suyas.len(), usize::from(POR_USUARIO));
        assert!(Plaza::ocupar(&sesiones, 1000, 1).is_none());
        let mut consola = Plaza::ocupar(&sesiones, 470, 0).expect("otro usuario");
        consola.suscribir();
        suyas[0].suscribir();
        assert_eq!(bloquear(&sesiones).suscritas(), [1, 1]);
        drop(suyas);
        assert_eq!(bloquear(&sesiones).suscritas(), [1, 0]);
        assert!(Plaza::ocupar(&sesiones, 1000, 1).is_some());
    }
}
