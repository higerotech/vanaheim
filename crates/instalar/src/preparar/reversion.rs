//! Los cambios que pueden dejar a Jeremi fuera del Pi (sshd y cortafuegos) y su reversión automática.
//!
//! Antes de tocar nada se guarda en disco el último estado confirmado y se arman dos mecanismos independientes que lo
//! reponen con `--preparar --revertir`: un temporizador de 120 s y una unidad que corre en el siguiente arranque,
//! porque el temporizador es transitorio y se pierde al reiniciar. `--confirmar` borra lo guardado, y solo eso hace
//! permanentes los cambios.
//!
//! Lo guardado no se sustituye mientras siga pendiente: con dos ejecuciones sin confirmar se vuelve al estado previo a
//! la primera.

use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use super::ficheros::{self, Permisos, Respaldos};
use super::programas::{NFT, SYSTEMD_RUN, correr, propiedad, systemctl};
use super::red::Red;
use super::sshd::{DROP_IN, RUTA_DROP_IN};
use super::temporal::Temporal;
use crate::fallo::Fallo;

/// Segundos para confirmar.
pub const PLAZO: u32 = 120;

/// Estado del instalador; persiste entre arranques, al contrario que `/run`.
const DIR: &str = "/var/lib/vanaheim-instalar";
/// Último estado confirmado. Que exista significa que hay cambios sin confirmar.
const PENDIENTE: &str = "/var/lib/vanaheim-instalar/pendiente";
/// Marca de que la reversión empezó: lo que se escriba desde entonces puede quedarse sin deshacer.
const REVIRTIENDO: &str = "/var/lib/vanaheim-instalar/pendiente/revirtiendo";
/// Copia de este binario para la reversión: el original puede estar en un directorio que se borre o no se monte.
pub const COPIA: &str = "/var/lib/vanaheim-instalar/vanaheim-instalar";
/// Cómo lista nft la tabla recién cargada, para saber en la siguiente ejecución si alguien la cambió.
const LISTADO: &str = "/var/lib/vanaheim-instalar/cortafuegos.listado";

/// Reglas del cortafuegos, y también lo que carga su unidad al arrancar.
const REGLAS: &str = "/etc/vanaheim/cortafuegos.nft";
const CORTAFUEGOS: &str = "vanaheim-cortafuegos.service";
const RUTA_CORTAFUEGOS: &str = "/etc/systemd/system/vanaheim-cortafuegos.service";
const UNIDAD_CORTAFUEGOS: &str =
    include_str!("../../../../deploy/nftables/vanaheim-cortafuegos.service");

const TEMPORIZADOR: &str = "vanaheim-revertir.timer";
const SERVICIO: &str = "vanaheim-revertir.service";
const ARRANQUE: &str = "vanaheim-revertir-arranque.service";
const RUTA_ARRANQUE: &str = "/etc/systemd/system/vanaheim-revertir-arranque.service";
/// Corre antes que el cortafuegos y que ssh, para que ninguno llegue a usar lo que no se confirmó. Con un plazo: un
/// oneshot no lo tiene por defecto, y uno atascado dejaría al Pi sin arrancar.
const UNIDAD_ARRANQUE: &str = "\
# La pone y la quita `vanaheim-instalar --preparar`: solo existe mientras haya cambios sin confirmar.
[Unit]
Description=Vanaheim: deshace los cambios de sshd y cortafuegos sin confirmar
DefaultDependencies=no
After=local-fs.target
Before=vanaheim-cortafuegos.service ssh.service ssh.socket network-pre.target sysinit.target shutdown.target
Conflicts=shutdown.target
RequiresMountsFor=/var/lib/vanaheim-instalar /etc

[Service]
Type=oneshot
TimeoutStartSec=60
ExecStart=/var/lib/vanaheim-instalar/vanaheim-instalar --preparar --revertir

[Install]
WantedBy=sysinit.target
";

/// Los ficheros que se reponen al revertir. El orden numera sus copias en `pendiente/`.
const GESTIONADOS: [&str; 4] = [RUTA_DROP_IN, REGLAS, RUTA_CORTAFUEGOS, LISTADO];

/// Tabla de nftables de Vanaheim.
const TABLA: [&str; 3] = ["table", "inet", "vanaheim"];
/// Deja nftables sin la tabla, exista o no, dentro de una transacción.
const SIN_TABLA: &str = "table inet vanaheim\ndelete table inet vanaheim\n";

/// En qué quedó una ejecución de [`aplicar`].
#[derive(Debug, PartialEq, Eq)]
pub enum Resultado {
    /// Nada que cambiar y nada pendiente.
    Igual,
    /// Nada que cambiar, pero sigue pendiente lo de una ejecución anterior.
    SiguePendiente,
    /// Cambios aplicados y reversión armada.
    Cambiado(Vec<String>),
}

/// Aplica sshd y, si hay `red.conf`, el cortafuegos; con la reversión armada antes del primer cambio. Si algo falla a
/// medias, revierte en el acto.
pub fn aplicar(red: Option<&Red>, respaldos: &mut Respaldos) -> Result<Resultado, Fallo> {
    // Antes de mirar qué falta: si la reversión actúa después, lo mirado ya no vale.
    let habia = hay_pendiente()?;
    let cambia_ssh = ssh_difiere()?;
    let pedidas = red.map(Red::reglas);
    let mut reglas = pedidas.clone();
    if let Some(r) = &reglas
        && !cortafuegos_difiere(r)?
    {
        reglas = None;
    }
    if !cambia_ssh && reglas.is_none() {
        if !habia {
            return Ok(Resultado::Igual);
        }
        let sigue = exigir_pendiente();
        // Ni desarma la reversión ni la aplaza. Solo la repone si se perdió (por ejemplo, si falló al dispararse).
        if !activa(TEMPORIZADOR)? && !activa(SERVICIO)? {
            armar()?;
        }
        return sigue
            .and_then(|()| exigir_pendiente())
            .map(|()| Resultado::SiguePendiente);
    }
    let mut estado = None;
    let resultado: Result<_, Fallo> = (|| {
        if habia {
            exigir_pendiente()?;
        } else {
            guardar(&estado_actual()?)?;
        }
        // En memoria también: si la reversión se dispara a mitad, borra lo guardado.
        estado = Some(leer_estado()?);
        armar()?;
        let hecho = cambiar(cambia_ssh, reglas.as_deref(), respaldos)?;
        // Un 0 promete que todo está puesto, también lo que ya lo estaba al empezar.
        let falta_nft = match &pedidas {
            Some(r) => cortafuegos_difiere(r)?,
            None => false,
        };
        if falta_nft || ssh_difiere()? {
            return Err(Fallo::Otro(
                "sshd o el cortafuegos cambiaron mientras se aplicaban los cambios".to_string(),
            ));
        }
        // Lo último, con todo ya escrito: si la reversión no ha empezado aquí, cuando empiece lo deshará entero.
        exigir_pendiente()?;
        Ok(hecho)
    })();
    match resultado {
        Ok(hecho) => Ok(Resultado::Cambiado(hecho)),
        Err(fallo) => {
            let fin = match abandonar(estado.as_ref()) {
                Ok(()) => {
                    "se deshicieron los cambios sin confirmar de sshd y cortafuegos".to_string()
                }
                Err(e) => format!("y al deshacer los cambios también falló: {e}"),
            };
            Err(Fallo::Otro(format!("{fallo}; {fin}")))
        }
    }
}

/// Vuelve a `estado` tras un fallo a medias. Si la reversión automática ya se disparó, sus dos mecanismos pueden no estar:
/// se arman otra vez antes de deshacer, por si esto también se queda a medias.
fn abandonar(estado: Option<&Estado>) -> Result<(), Fallo> {
    let Some(estado) = estado else {
        return revertir().map(|_| ());
    };
    // Ante la duda, como si se hubiera disparado: ningún fallo de aquí impide deshacer, que es lo que devuelve el acceso.
    let rearmado = if disparada().unwrap_or(true) {
        // Primero se para la reversión en curso: al terminar borraría lo que se guarda aquí.
        parar_temporizador(true)
            .and_then(|()| guardar(estado))
            .and_then(|()| armar())
    } else {
        Ok(())
    };
    match (deshacer(estado), rearmado) {
        (Err(e), Err(r)) => Err(Fallo::Otro(format!(
            "{e}; y no se pudo volver a armar la reversión: {r}"
        ))),
        (resultado, _) => resultado,
    }
}

/// Si el drop-in de sshd no está exactamente como lo deja `--preparar`.
fn ssh_difiere() -> Result<bool, Fallo> {
    ficheros::esta(
        Path::new(RUTA_DROP_IN),
        DROP_IN.as_bytes(),
        Permisos::CONFIGURACION,
    )
    .map(|igual| !igual)
}

fn cambiar(
    cambia_ssh: bool,
    reglas: Option<&str>,
    respaldos: &mut Respaldos,
) -> Result<Vec<String>, Fallo> {
    let mut hecho = Vec::new();
    if cambia_ssh {
        exigir_pendiente()?;
        ficheros::poner(
            Path::new(RUTA_DROP_IN),
            DROP_IN.as_bytes(),
            Permisos::CONFIGURACION,
            respaldos,
        )?;
        recargar_ssh()?;
        hecho.push("sshd: root no entra y solo entra jalcala".to_string());
    }
    if let Some(reglas) = reglas {
        exigir_pendiente()?;
        ficheros::poner(
            Path::new(REGLAS),
            reglas.as_bytes(),
            Permisos::CONFIGURACION,
            respaldos,
        )?;
        ficheros::poner(
            Path::new(RUTA_CORTAFUEGOS),
            UNIDAD_CORTAFUEGOS.as_bytes(),
            Permisos::CONFIGURACION,
            respaldos,
        )?;
        orden(&["daemon-reload"])?;
        orden(&["enable", CORTAFUEGOS])?;
        // Por la propia unidad: así se prueba a la vez que las reglas volverán al arrancar.
        orden(&["restart", CORTAFUEGOS])?;
        let listado = listar_tabla()?
            .ok_or_else(|| Fallo::Otro(format!("{CORTAFUEGOS} no cargó la tabla inet vanaheim")))?;
        ficheros::escribir(
            Path::new(LISTADO),
            listado.as_bytes(),
            Permisos::CONFIGURACION,
        )?;
        hecho.push("cortafuegos: tabla inet vanaheim cargada".to_string());
    }
    Ok(hecho)
}

/// Si la reversión empezó o terminó. Pasa si esta ejecución estuvo parada tanto que la reversión dejó de esperar el
/// cerrojo, o si un intento anterior de reversión falló y está por repetirse.
fn disparada() -> Result<bool, Fallo> {
    Ok(!hay_pendiente()? || Path::new(REVIRTIENDO).exists())
}

/// Error si la reversión ya se disparó: no se sabe si algo desharía lo que se escriba desde ahora.
fn exigir_pendiente() -> Result<(), Fallo> {
    if !disparada()? {
        return Ok(());
    }
    Err(Fallo::Otro(
        "la reversión automática ya se disparó; no se sigue con los cambios".to_string(),
    ))
}

/// Comprueba las reglas con `nft -c`, que no carga nada. Código 8 si no pasan.
pub fn comprobar_reglas(red: &Red, tmp: &Path) -> Result<(), Fallo> {
    let ruta = tmp.join("cortafuegos.nft");
    fs::write(&ruta, red.reglas())
        .map_err(|e| Fallo::es(&format!("no se pudo escribir {}", ruta.display()), &e))?;
    correr(NFT, &["-c", "-f", &ruta.to_string_lossy()])
        .map(|_| ())
        .map_err(|e| Fallo::Precondicion(format!("las reglas de nft no son válidas: {e}")))
}

/// Si el cortafuegos no está exactamente como lo deja `--preparar`: fichero, unidad, habilitación y tabla cargada.
fn cortafuegos_difiere(reglas: &str) -> Result<bool, Fallo> {
    let igual = ficheros::esta(
        Path::new(REGLAS),
        reglas.as_bytes(),
        Permisos::CONFIGURACION,
    )? && ficheros::esta(
        Path::new(RUTA_CORTAFUEGOS),
        UNIDAD_CORTAFUEGOS.as_bytes(),
        Permisos::CONFIGURACION,
    )? && habilitada(CORTAFUEGOS)?;
    if !igual {
        return Ok(true);
    }
    let cargada = listar_tabla()?;
    Ok(cargada.is_none() || cargada != ficheros::leer_texto(Path::new(LISTADO))?)
}

/// La tabla `inet vanaheim` tal como la lista nft (sin handles), o `None` si no está.
fn listar_tabla() -> Result<Option<String>, Fallo> {
    let tablas = correr(NFT, &["list", "tables"]).map_err(Fallo::Otro)?;
    if !tablas
        .lines()
        .any(|l| l.split_whitespace().eq(TABLA.iter().copied()))
    {
        return Ok(None);
    }
    correr(NFT, &["list", "table", "inet", "vanaheim"])
        .map(Some)
        .map_err(Fallo::Otro)
}

/// Hace permanente lo pendiente. Devuelve `false` si no había nada.
pub fn confirmar() -> Result<bool, Fallo> {
    let habia = hay_pendiente()?;
    if habia {
        // Este renombrado es lo que confirma: desde aquí, una reversión que se dispare no encuentra nada que deshacer.
        olvidar()?;
    }
    desarmar(true)?;
    Ok(habia)
}

/// Repone el último estado confirmado. Devuelve `false` si no había nada pendiente.
///
/// Un fallo en un paso no impide los demás: lo que importa es recuperar el acceso. Si hubo alguno, lo guardado se
/// conserva para que `--revertir` o el siguiente arranque lo intenten otra vez.
pub fn revertir() -> Result<bool, Fallo> {
    if !hay_pendiente()? {
        desarmar(!soy_el_servicio())?;
        return Ok(false);
    }
    let estado = leer_estado()?;
    // Antes del primer cambio. Sin la marca se revierte igual: es más importante recuperar el acceso.
    let _ = ficheros::escribir(Path::new(REVIRTIENDO), b"", PRIVADO);
    deshacer(&estado)?;
    Ok(true)
}

/// Repone `estado`, olvida lo pendiente y desarma la reversión.
fn deshacer(estado: &Estado) -> Result<(), Fallo> {
    let mut fallos: Vec<String> = Vec::new();
    let mut anotar = |r: Result<(), Fallo>| {
        if let Err(f) = r {
            fallos.push(f.to_string());
        }
    };
    if estado.ficheros[2].is_none() && Path::new(RUTA_CORTAFUEGOS).exists() {
        anotar(quitar_unidad(CORTAFUEGOS, Path::new(RUTA_CORTAFUEGOS)));
    }
    for (ruta, previo) in GESTIONADOS.iter().zip(&estado.ficheros) {
        anotar(reponer(Path::new(ruta), previo.as_ref()));
    }
    anotar(orden(&["daemon-reload"]));
    // Si no llegó a cargar, la unidad ya borrada seguiría saliendo como failed.
    let _ = systemctl(&["reset-failed", CORTAFUEGOS]);
    if estado.ficheros[2].is_some() {
        let verbo = if estado.habilitada {
            "enable"
        } else {
            "disable"
        };
        anotar(orden(&[verbo, CORTAFUEGOS]));
    }
    anotar(reponer_tabla(estado.tabla.as_deref()));
    // Siempre, aunque el drop-in no cambie ahora: pudo reponerlo un intento anterior que no llegó a recargar.
    anotar(recargar_ssh());
    if !fallos.is_empty() {
        return Err(Fallo::Otro(format!(
            "la reversión no terminó bien: {}",
            fallos.join("; ")
        )));
    }
    olvidar()?;
    desarmar(!soy_el_servicio())
}

fn reponer(ruta: &Path, previo: Option<&(Vec<u8>, Permisos)>) -> Result<(), Fallo> {
    match previo {
        Some((datos, permisos)) if ficheros::esta(ruta, datos, *permisos)? => Ok(()),
        Some((datos, permisos)) => ficheros::escribir(ruta, datos, *permisos),
        None => ficheros::quitar(ruta),
    }
}

fn reponer_tabla(previa: Option<&str>) -> Result<(), Fallo> {
    let tmp = Temporal::nuevo()?;
    let ruta = tmp.ruta().join("tabla.nft");
    let mut texto = SIN_TABLA.to_string();
    texto.push_str(previa.unwrap_or_default());
    fs::write(&ruta, texto)
        .map_err(|e| Fallo::es(&format!("no se pudo escribir {}", ruta.display()), &e))?;
    correr(NFT, &["-f", &ruta.to_string_lossy()])
        .map(|_| ())
        .map_err(Fallo::Otro)
}

/// Recarga sshd si está en marcha. Al arrancar todavía no lo está, y un `reload` a secas esperaría a un arranque que a
/// su vez espera a esta reversión.
fn recargar_ssh() -> Result<(), Fallo> {
    orden(&["try-reload-or-restart", "ssh.service"])
}

/// Lo que había antes de la primera ejecución sin confirmar.
struct Estado {
    ficheros: Vec<Option<(Vec<u8>, Permisos)>>,
    habilitada: bool,
    tabla: Option<String>,
}

fn hay_pendiente() -> Result<bool, Fallo> {
    match fs::symlink_metadata(PENDIENTE) {
        Ok(_) => Ok(true),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(Fallo::es(&format!("no se pudo consultar {PENDIENTE}"), &e)),
    }
}

/// Permisos de lo que se guarda: puede llevar la configuración de red.
const PRIVADO: Permisos = Permisos {
    modo: 0o600,
    uid: 0,
    gid: 0,
};

/// Cómo está ahora lo que gestiona la reversión.
fn estado_actual() -> Result<Estado, Fallo> {
    let mut previos = Vec::new();
    for ruta in GESTIONADOS {
        previos.push(ficheros::leer(Path::new(ruta))?);
    }
    Ok(Estado {
        ficheros: previos,
        habilitada: habilitada(CORTAFUEGOS)?,
        tabla: listar_tabla()?,
    })
}

/// Guarda `estado` como el último confirmado, salvo que ya haya uno pendiente. Se escribe aparte y se coloca con un
/// `rename(2)`: o está entero o no está.
fn guardar(estado: &Estado) -> Result<(), Fallo> {
    if hay_pendiente()? {
        return Ok(());
    }
    ficheros::crear_dir(Path::new(DIR), 0o700)?;
    let nuevo = PathBuf::from(format!("{PENDIENTE}.nuevo"));
    borrar_dir(&nuevo)?;
    ficheros::crear_dir(&nuevo, 0o700)?;
    let escribir =
        |nombre: &str, datos: &[u8]| ficheros::escribir(&nuevo.join(nombre), datos, PRIVADO);
    let mut indice = String::new();
    for (i, previo) in estado.ficheros.iter().enumerate() {
        match previo {
            Some((datos, p)) => {
                escribir(&i.to_string(), datos)?;
                indice.push_str(&format!("{i} {:o} {} {}\n", p.modo, p.uid, p.gid));
            }
            None => indice.push_str(&format!("{i} ausente\n")),
        }
    }
    if estado.habilitada {
        indice.push_str("habilitada\n");
    }
    if let Some(tabla) = &estado.tabla {
        escribir("tabla", tabla.as_bytes())?;
        indice.push_str("tabla\n");
    }
    escribir("indice", indice.as_bytes())?;
    fs::rename(&nuevo, PENDIENTE)
        .map_err(|e| Fallo::es(&format!("no se pudo crear {PENDIENTE}"), &e))?;
    ficheros::sincronizar(Path::new(DIR))
}

fn leer_estado() -> Result<Estado, Fallo> {
    let dir = Path::new(PENDIENTE);
    let falta = |que: &str| Fallo::Otro(format!("{PENDIENTE} está incompleto: falta {que}"));
    let texto = ficheros::leer_texto(&dir.join("indice"))?.ok_or_else(|| falta("indice"))?;
    let indice = analizar_indice(&texto)
        .ok_or_else(|| Fallo::Otro(format!("{PENDIENTE}/indice no se entiende")))?;
    let mut previos = Vec::new();
    for (i, permisos) in indice.permisos.iter().enumerate() {
        previos.push(match permisos {
            Some(p) => {
                let nombre = i.to_string();
                let (datos, _) =
                    ficheros::leer(&dir.join(&nombre))?.ok_or_else(|| falta(&nombre))?;
                Some((datos, *p))
            }
            None => None,
        });
    }
    let tabla = if indice.tabla {
        Some(ficheros::leer_texto(&dir.join("tabla"))?.ok_or_else(|| falta("tabla"))?)
    } else {
        None
    };
    Ok(Estado {
        ficheros: previos,
        habilitada: indice.habilitada,
        tabla,
    })
}

/// Lo que dice `pendiente/indice`.
#[derive(Debug, PartialEq, Eq)]
struct Indice {
    permisos: [Option<Permisos>; GESTIONADOS.len()],
    habilitada: bool,
    tabla: bool,
}

/// `N modo uid gid` o `N ausente` por cada fichero gestionado, y las marcas `habilitada` y `tabla`. `None` si falta o
/// sobra algo: mejor no revertir a ciegas que borrar un fichero que sí existía.
fn analizar_indice(texto: &str) -> Option<Indice> {
    let mut vistos: [Option<Option<Permisos>>; GESTIONADOS.len()] = [None; GESTIONADOS.len()];
    let mut habilitada = false;
    let mut tabla = false;
    for linea in texto.lines() {
        let partes: Vec<&str> = linea.split(' ').collect();
        match partes.as_slice() {
            ["habilitada"] => habilitada = true,
            ["tabla"] => tabla = true,
            [i, "ausente"] => *vistos.get_mut(i.parse::<usize>().ok()?)? = Some(None),
            [i, modo, uid, gid] => {
                *vistos.get_mut(i.parse::<usize>().ok()?)? = Some(Some(Permisos {
                    modo: u32::from_str_radix(modo, 8).ok()?,
                    uid: uid.parse().ok()?,
                    gid: gid.parse().ok()?,
                }));
            }
            _ => return None,
        }
    }
    let mut permisos = [None; GESTIONADOS.len()];
    for (p, visto) in permisos.iter_mut().zip(vistos) {
        *p = visto?;
    }
    Some(Indice {
        permisos,
        habilitada,
        tabla,
    })
}

/// Borra lo guardado. El renombrado previo hace que deje de estar pendiente de una vez, también ante un corte de luz.
fn olvidar() -> Result<(), Fallo> {
    let viejo = PathBuf::from(format!("{PENDIENTE}.viejo"));
    borrar_dir(&viejo)?;
    match fs::rename(PENDIENTE, &viejo) {
        // Otra reversión, la que no esperó el cerrojo, pudo retirarlo antes.
        Err(e) if e.kind() != io::ErrorKind::NotFound => {
            return Err(Fallo::es(&format!("no se pudo retirar {PENDIENTE}"), &e));
        }
        _ => {}
    }
    ficheros::sincronizar(Path::new(DIR))?;
    borrar_dir(&viejo)
}

fn borrar_dir(dir: &Path) -> Result<(), Fallo> {
    match fs::remove_dir_all(dir) {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(Fallo::es(
            &format!("no se pudo borrar {}", dir.display()),
            &e,
        )),
    }
}

/// Arma la reversión: primero la unidad del arranque y después el temporizador, que cuenta el plazo entero desde
/// ahora aunque ya hubiera otro.
fn armar() -> Result<(), Fallo> {
    let binario = fs::read("/proc/self/exe")
        .map_err(|e| Fallo::es("no se pudo leer el propio ejecutable", &e))?;
    ficheros::escribir(
        Path::new(COPIA),
        &binario,
        Permisos {
            modo: 0o700,
            uid: 0,
            gid: 0,
        },
    )?;
    let ruta = Path::new(RUTA_ARRANQUE);
    if !ficheros::esta(ruta, UNIDAD_ARRANQUE.as_bytes(), Permisos::CONFIGURACION)? {
        ficheros::escribir(ruta, UNIDAD_ARRANQUE.as_bytes(), Permisos::CONFIGURACION)?;
        orden(&["daemon-reload"])?;
    }
    if !habilitada(ARRANQUE)? {
        orden(&["enable", ARRANQUE])?;
        ficheros::sincronizar(Path::new("/etc/systemd/system/sysinit.target.wants"))?;
        ficheros::sincronizar(Path::new("/etc/systemd/system"))?;
    }
    parar_temporizador(true)?;
    // De un intento de reversión que falló o que se acaba de parar.
    ficheros::quitar(Path::new(REVIRTIENDO))?;
    // Un servicio en failed de una reversión anterior impediría crear otro con el mismo nombre.
    let _ = systemctl(&["reset-failed", TEMPORIZADOR, SERVICIO]);
    correr(
        SYSTEMD_RUN,
        &[
            "--unit=vanaheim-revertir",
            "--description=Vanaheim: deshace los cambios de sshd y cortafuegos sin confirmar",
            &format!("--on-active={PLAZO}s"),
            "--timer-property=AccuracySec=1s",
            // Si la reversión falla o muere, se repite: sin ella el Pi podría quedarse cerrado.
            "--property=Restart=on-failure",
            "--property=RestartSec=15s",
            COPIA,
            "--preparar",
            "--revertir",
        ],
    )
    .map(|_| ())
    .map_err(Fallo::Otro)
}

/// Quita los dos mecanismos sin dejar rastro. Sin nada que quitar, no toca nada. `servicio`: parar también el servicio
/// del temporizador, que puede estar esperando el cerrojo o un reintento; nunca desde él mismo.
fn desarmar(servicio: bool) -> Result<(), Fallo> {
    parar_temporizador(servicio)?;
    if Path::new(RUTA_ARRANQUE).exists() {
        quitar_unidad(ARRANQUE, Path::new(RUTA_ARRANQUE))?;
        orden(&["daemon-reload"])?;
    }
    ficheros::quitar(Path::new(COPIA))
}

fn parar_temporizador(servicio: bool) -> Result<(), Fallo> {
    if activa(TEMPORIZADOR)? {
        orden(&["stop", TEMPORIZADOR])?;
    }
    if servicio && activa(SERVICIO)? {
        orden(&["stop", SERVICIO])?;
    }
    Ok(())
}

/// Deshabilita una unidad y borra su fichero. La del arranque no se para: puede ser quien está corriendo esto.
fn quitar_unidad(unidad: &str, ruta: &Path) -> Result<(), Fallo> {
    if unidad != ARRANQUE {
        orden(&["stop", unidad])?;
    }
    orden(&["disable", unidad])?;
    ficheros::quitar(ruta)
}

/// Si quien corre es el servicio del temporizador, y no una persona o la unidad del arranque.
fn soy_el_servicio() -> bool {
    fs::read_to_string("/proc/self/cgroup").is_ok_and(|t| t.contains(SERVICIO))
}

/// Si la unidad está en marcha o arrancando (un oneshot que corre está en `activating`).
fn activa(unidad: &str) -> Result<bool, Fallo> {
    let estado = propiedad(unidad, "ActiveState").map_err(Fallo::Otro)?;
    Ok(matches!(
        estado.as_str(),
        "active" | "activating" | "reloading"
    ))
}

fn habilitada(unidad: &str) -> Result<bool, Fallo> {
    propiedad(unidad, "UnitFileState")
        .map(|e| e == "enabled")
        .map_err(Fallo::Otro)
}

fn orden(args: &[&str]) -> Result<(), Fallo> {
    systemctl(args).map(|_| ()).map_err(Fallo::Otro)
}

#[cfg(test)]
mod pruebas {
    use super::{Permisos, analizar_indice};

    #[test]
    fn indice_completo() {
        let i = analizar_indice("0 644 0 0\n1 ausente\n2 600 1 2\n3 ausente\ntabla\n")
            .expect("índice válido");
        assert_eq!(i.permisos[0], Some(Permisos::CONFIGURACION));
        assert_eq!(i.permisos[1], None);
        assert_eq!(
            i.permisos[2],
            Some(Permisos {
                modo: 0o600,
                uid: 1,
                gid: 2
            })
        );
        assert!(i.tabla && !i.habilitada);
    }

    #[test]
    fn indice_incompleto_o_raro() {
        for malo in [
            "",
            "0 ausente\n1 ausente\n2 ausente\n",
            "0 ausente\n1 ausente\n2 ausente\n3 ausente\n4 ausente\n",
            "0 ausente\n1 ausente\n2 ausente\n3 9z9 0 0\n",
            "0 ausente\n1 ausente\n2 ausente\n3 ausente\notra\n",
        ] {
            assert_eq!(analizar_indice(malo), None, "{malo:?}");
        }
    }
}
