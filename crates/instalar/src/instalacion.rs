//! Las dos órdenes: instalar una versión verificada y volver a la anterior.
//!
//! Disposición en disco (ADR-0001): `/opt/vanaheim/X.Y.Z/` por versión, y los enlaces simbólicos `actual` y
//! `anterior`. Un enlace se cambia siempre creando uno nuevo con nombre temporal y renombrándolo encima del viejo
//! (`rename(2)` es atómico): quien lea `/opt/vanaheim/actual/...` ve la versión vieja o la nueva, nunca un hueco.
//!
//! Orden de las comprobaciones: nada se escribe hasta que la firma, el nombre, la suma y la versión están
//! verificados (códigos 3 y 5 sin tocar nada). El paquete se valida entero en memoria antes de extraerlo (código 4).

use std::ffi::OsStr;
use std::fs::{self, DirBuilder, File, TryLockError};
use std::io::{self, Read};
use std::os::unix::fs::{DirBuilderExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::AtomicBool;

use signal_hook::consts::{SIGHUP, SIGINT, SIGTERM};

use crate::args::Orden;
use crate::fallo::Fallo;
use crate::paquete;
use crate::salud;
use crate::systemd;
use crate::verificar;
use crate::version::Version;

/// Directorio de las versiones instaladas.
const BASE: &str = "/opt/vanaheim";
/// Cerrojo contra dos instalaciones a la vez; en `/run`, fuera de `/opt/vanaheim`.
const CERROJO: &str = "/run/vanaheim-instalar.lock";
/// Tope del tar.gz que se lee en memoria.
const TOPE_PAQUETE: u64 = 256 * 1024 * 1024;
/// Tope de `SHA256SUMS` y de su firma.
const TOPE_TEXTO: u64 = 1024 * 1024;

/// Ejecuta la orden y devuelve el mensaje de éxito.
pub fn ejecutar(orden: &Orden) -> Result<String, Fallo> {
    let _cerrojo = cerrojo()?;
    let base = Path::new(BASE);
    match orden {
        Orden::Instalar {
            desde,
            sumas,
            firma,
            forzar_version,
        } => instalar(base, desde, sumas, firma, *forzar_version),
        Orden::Volver => volver(base),
    }
}

/// Toma el cerrojo exclusivo; se suelta al cerrar el fichero, también si el proceso muere.
fn cerrojo() -> Result<File, Fallo> {
    let f = File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .open(CERROJO)
        .map_err(|e| Fallo::es(&format!("no se pudo abrir el cerrojo {CERROJO}"), &e))?;
    match f.try_lock() {
        Ok(()) => Ok(f),
        Err(TryLockError::WouldBlock) => Err(Fallo::Otro(
            "hay otra ejecución de vanaheim-instalar en curso".into(),
        )),
        Err(TryLockError::Error(e)) => Err(Fallo::es(
            &format!("no se pudo tomar el cerrojo {CERROJO}"),
            &e,
        )),
    }
}

/// Lee como mucho `tope` bytes de `ruta`; más es un error.
fn leer_con_tope(ruta: &Path, tope: u64, que: &str) -> Result<Vec<u8>, Fallo> {
    let f = File::open(ruta)
        .map_err(|e| Fallo::es(&format!("no se pudo leer {que} {}", ruta.display()), &e))?;
    let mut datos = Vec::new();
    f.take(tope + 1)
        .read_to_end(&mut datos)
        .map_err(|e| Fallo::es(&format!("no se pudo leer {que} {}", ruta.display()), &e))?;
    if u64::try_from(datos.len()).unwrap_or(u64::MAX) > tope {
        return Err(Fallo::Otro(format!(
            "{que} {} pasa de {tope} bytes",
            ruta.display()
        )));
    }
    Ok(datos)
}

/// Estado de los dos enlaces.
struct Enlaces {
    /// Destino tal cual de `actual` y su versión, si existe.
    actual: Option<(PathBuf, Version)>,
    /// Destino tal cual de `anterior` y su versión, si existe.
    anterior: Option<(PathBuf, Version)>,
}

/// Lee un enlace de `base`. Un enlace que no existe es `None`; uno que no apunta a `X.Y.Z` es un error.
fn leer_enlace(base: &Path, nombre: &str) -> Result<Option<(PathBuf, Version)>, Fallo> {
    let ruta = base.join(nombre);
    match fs::read_link(&ruta) {
        Ok(destino) => {
            let version = destino
                .file_name()
                .and_then(OsStr::to_str)
                .and_then(Version::analizar)
                .filter(|_| {
                    destino
                        .parent()
                        .is_none_or(|p| p.as_os_str().is_empty() || p == base)
                });
            match version {
                Some(v) => Ok(Some((destino, v))),
                None => Err(Fallo::Otro(format!(
                    "{} apunta a {}, que no es una versión de {BASE}",
                    ruta.display(),
                    destino.display()
                ))),
            }
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(Fallo::es(
            &format!("no se pudo leer el enlace {}", ruta.display()),
            &e,
        )),
    }
}

fn leer_enlaces(base: &Path) -> Result<Enlaces, Fallo> {
    Ok(Enlaces {
        actual: leer_enlace(base, "actual")?,
        anterior: leer_enlace(base, "anterior")?,
    })
}

fn instalar(
    base: &Path,
    desde: &Path,
    sumas: &Path,
    firma: &Path,
    forzar_version: bool,
) -> Result<String, Fallo> {
    // 1. Verificación (código 3): clave, firma, nombre, suma. Nada se escribe antes de terminarla.
    let clave = fs::read_to_string(verificar::CLAVE_PUBLICA).map_err(|e| {
        Fallo::Verificacion(format!(
            "no se pudo leer la clave pública {}: {e}",
            verificar::CLAVE_PUBLICA
        ))
    })?;
    let texto_sumas = leer_con_tope(sumas, TOPE_TEXTO, "SHA256SUMS")?;
    let texto_firma = leer_con_tope(firma, TOPE_TEXTO, "la firma")?;
    let texto_firma = String::from_utf8(texto_firma).map_err(|_| {
        Fallo::Verificacion("la firma de SHA256SUMS no es una firma minisign válida".into())
    })?;
    verificar::firma(&clave, &texto_sumas, &texto_firma)?;
    let nombre = desde.file_name().and_then(OsStr::to_str).ok_or_else(|| {
        Fallo::Verificacion(format!(
            "el nombre de {} no figura en SHA256SUMS",
            desde.display()
        ))
    })?;
    let (version, suma) = verificar::nombre(&texto_sumas, nombre)?;
    let tar_gz = leer_con_tope(desde, TOPE_PAQUETE, "el paquete")?;
    verificar::suma(&tar_gz, &suma, nombre)?;

    // 2. Versión (códigos 0 y 5), todavía sin tocar nada.
    let enlaces = leer_enlaces(base)?;
    if let Some((_, instalada)) = &enlaces.actual {
        if version == *instalada {
            return Ok(format!(
                "la versión {version} ya es la actual; no hay nada que hacer"
            ));
        }
        if version < *instalada && !forzar_version {
            return Err(Fallo::Inferior(format!(
                "la versión {version} es inferior a la actual {instalada}; para instalarla, --forzar-version"
            )));
        }
    }

    // 3. Paquete (código 4): se valida entero en memoria.
    let entradas = paquete::leer(&tar_gz)?;
    drop(tar_gz);

    // 4. A partir de aquí se escribe. Un Ctrl-C o un corte de la sesión ssh ya no interrumpen la orden: dejarían una
    // versión a medias o sin comprobar su salud.
    proteger_de_senales();
    crear_base(base)?;
    limpiar_temporales(base)?;
    let pid = std::process::id();
    let nombre_version = version.to_string();
    let dir_version = base.join(&nombre_version);
    let nuevo = base.join(format!(".nuevo-{nombre_version}-{pid}"));
    if let Err(e) = paquete::extraer(&entradas, &nuevo) {
        let _ = fs::remove_dir_all(&nuevo);
        return Err(Fallo::es(
            &format!("no se pudo extraer el paquete en {}", nuevo.display()),
            &e,
        ));
    }
    drop(entradas);
    // El directorio de la versión puede existir ya: es el de `anterior` tras un --volver, o un resto. Se aparta
    // intacto y se repone si la versión nueva no queda sana.
    let respaldo = base.join(format!(".respaldo-{nombre_version}-{pid}"));
    let habia_dir = existe(&dir_version)?;
    if habia_dir {
        fs::rename(&dir_version, &respaldo).map_err(|e| {
            let _ = fs::remove_dir_all(&nuevo);
            Fallo::es(&format!("no se pudo apartar {}", dir_version.display()), &e)
        })?;
    }
    if let Err(e) = fs::rename(&nuevo, &dir_version) {
        let _ = fs::remove_dir_all(&nuevo);
        if habia_dir {
            let _ = fs::rename(&respaldo, &dir_version);
        }
        return Err(Fallo::es(
            &format!("no se pudo colocar {}", dir_version.display()),
            &e,
        ));
    }
    if let Err(f) = sincronizar(base) {
        deshacer_directorio(&dir_version, &respaldo, habia_dir);
        return Err(f);
    }

    // 5. Unidades que hay que reiniciar: activas, de Vanaheim y cuyo binario cambia.
    let dir_actual = enlaces
        .actual
        .as_ref()
        .map(|(_, v)| base.join(v.to_string()));
    let unidades = match a_reiniciar(dir_actual.as_deref(), &dir_version) {
        Ok(u) => u,
        Err(f) => {
            deshacer_directorio(&dir_version, &respaldo, habia_dir);
            return Err(f);
        }
    };

    // 6. Cambio de enlaces: primero `anterior` (a la versión que era actual), después `actual`.
    let cambio = (|| {
        if let Some((destino, _)) = &enlaces.actual {
            poner_enlace(base, "anterior", destino)?;
        }
        poner_enlace(base, "actual", Path::new(&nombre_version))?;
        sincronizar(base)
    })();
    if let Err(f) = cambio {
        let _ = restaurar_enlaces(base, &enlaces);
        deshacer_directorio(&dir_version, &respaldo, habia_dir);
        return Err(f);
    }

    // 7. Reinicio y salud.
    avisar_salud(&unidades);
    let resultado = systemd::reiniciar(&unidades).and_then(|()| salud::vigilar(&unidades));
    if let Err(causa) = resultado {
        let mut notas = Vec::new();
        if let Err(f) = restaurar_enlaces(base, &enlaces) {
            notas.push(format!("no se pudieron restaurar los enlaces: {f}"));
        }
        deshacer_directorio(&dir_version, &respaldo, habia_dir);
        if let Err(e) = systemd::reiniciar(&unidades) {
            notas.push(format!(
                "no se pudieron reiniciar con la versión anterior: {e}"
            ));
        } else if let Err(e) = salud::vigilar(&unidades) {
            notas.push(format!("con la versión anterior tampoco quedan sanas: {e}"));
        }
        let previa = enlaces
            .actual
            .as_ref()
            .map_or("ninguna".to_string(), |(_, v)| v.to_string());
        let mut mensaje = format!(
            "la versión {version} no pasó la comprobación de salud ({causa}); se volvió a la versión {previa}"
        );
        for n in notas {
            mensaje.push_str("; ");
            mensaje.push_str(&n);
        }
        return Err(Fallo::Salud(mensaje));
    }

    // 8. Retención: quedan la versión actual y la anterior.
    if habia_dir {
        borrar_dir(&respaldo);
    }
    let mut conservar = vec![nombre_version.clone()];
    if let Some((_, v)) = &enlaces.actual {
        conservar.push(v.to_string());
    }
    retener(base, &conservar);
    let _ = sincronizar(base);

    let previa = enlaces
        .actual
        .as_ref()
        .map_or("ninguna".to_string(), |(_, v)| v.to_string());
    Ok(format!(
        "instalada la versión {version} (anterior: {previa}); reiniciadas: {}",
        lista(&unidades)
    ))
}

fn volver(base: &Path) -> Result<String, Fallo> {
    let enlaces = leer_enlaces(base)?;
    let Some((destino_anterior, v_anterior)) = &enlaces.anterior else {
        return Err(Fallo::SinAnterior(format!(
            "no hay versión anterior a la que volver ({BASE}/anterior no existe)"
        )));
    };
    let dir_anterior = base.join(v_anterior.to_string());
    if !es_directorio(&dir_anterior) {
        return Err(Fallo::SinAnterior(format!(
            "no hay versión anterior a la que volver: falta el directorio {}",
            dir_anterior.display()
        )));
    }
    let Some((destino_actual, v_actual)) = &enlaces.actual else {
        return Err(Fallo::Otro(format!(
            "{BASE}/actual no existe; no hay versión actual de la que volver"
        )));
    };
    let dir_actual = base.join(v_actual.to_string());
    let unidades = a_reiniciar(Some(&dir_actual), &dir_anterior)?;
    proteger_de_senales();
    let cambio = poner_enlace(base, "actual", destino_anterior)
        .and_then(|()| poner_enlace(base, "anterior", destino_actual))
        .and_then(|()| sincronizar(base));
    if let Err(f) = cambio {
        // Un fallo a medias dejaría `actual` y `anterior` en la misma versión, y la otra sin enlace.
        let _ = restaurar_enlaces(base, &enlaces);
        return Err(f);
    }
    avisar_salud(&unidades);
    systemd::reiniciar(&unidades)
        .and_then(|()| salud::vigilar(&unidades))
        .map_err(|causa| {
            Fallo::Salud(format!(
                "se volvió a la versión {v_anterior}, pero no pasó la comprobación de salud: {causa}"
            ))
        })?;
    Ok(format!(
        "actual: {v_anterior}, anterior: {v_actual}; reiniciadas: {}",
        lista(&unidades)
    ))
}

/// Desde aquí SIGINT, SIGTERM y SIGHUP ya no terminan el proceso: la orden sigue hasta dejar los enlaces y los
/// servicios en un estado coherente (instalada y sana, o vuelta atrás). Un corte de corriente sigue sin cubrirse.
fn proteger_de_senales() {
    let recibida = Arc::new(AtomicBool::new(false));
    for senal in [SIGINT, SIGTERM, SIGHUP] {
        if let Err(e) = signal_hook::flag::register(senal, Arc::clone(&recibida)) {
            eprintln!(
                "vanaheim-instalar: aviso: no se pudo proteger la orden de la señal {senal}: {e}"
            );
        }
    }
}

/// Avisa de la espera de la salud, que puede durar hasta 30 s sin otra salida.
fn avisar_salud(unidades: &[String]) {
    if !unidades.is_empty() {
        println!(
            "vanaheim-instalar: reiniciando y comprobando la salud de: {}",
            lista(unidades)
        );
    }
}

/// Unidades activas de Vanaheim cuyo binario difiere en bytes entre `viejo` (si hay versión actual) y `nuevo`.
fn a_reiniciar(viejo: Option<&Path>, nuevo: &Path) -> Result<Vec<String>, Fallo> {
    let activas = systemd::activas_con_binario().map_err(Fallo::Otro)?;
    let mut res = Vec::new();
    for (unidad, binario) in activas {
        let cambia = match viejo {
            Some(v) => !mismos_bytes(
                &v.join("bin").join(&binario),
                &nuevo.join("bin").join(&binario),
            ),
            None => true,
        };
        if cambia && !res.contains(&unidad) {
            res.push(unidad);
        }
    }
    Ok(res)
}

/// Dos ficheros regulares con el mismo contenido; si alguno falta o no se puede leer, se tratan como distintos.
fn mismos_bytes(a: &Path, b: &Path) -> bool {
    match (fs::read(a), fs::read(b)) {
        (Ok(x), Ok(y)) => x == y,
        _ => false,
    }
}

/// Apunta el enlace `nombre` de `base` a `destino`: enlace temporal y `rename(2)` encima.
fn poner_enlace(base: &Path, nombre: &str, destino: &Path) -> Result<(), Fallo> {
    let temporal = base.join(format!(".{nombre}-{}", std::process::id()));
    let _ = fs::remove_file(&temporal);
    symlink(destino, &temporal).map_err(|e| {
        Fallo::es(
            &format!("no se pudo crear el enlace {}", temporal.display()),
            &e,
        )
    })?;
    fs::rename(&temporal, base.join(nombre)).map_err(|e| {
        let _ = fs::remove_file(&temporal);
        Fallo::es(&format!("no se pudo cambiar el enlace {BASE}/{nombre}"), &e)
    })
}

/// Deja `actual` y `anterior` como estaban.
fn restaurar_enlaces(base: &Path, enlaces: &Enlaces) -> Result<(), Fallo> {
    match &enlaces.actual {
        Some((destino, _)) => poner_enlace(base, "actual", destino)?,
        None => quitar(&base.join("actual"))?,
    }
    match &enlaces.anterior {
        Some((destino, _)) => poner_enlace(base, "anterior", destino)?,
        None => quitar(&base.join("anterior"))?,
    }
    sincronizar(base)
}

fn quitar(ruta: &Path) -> Result<(), Fallo> {
    match fs::remove_file(ruta) {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(Fallo::es(
            &format!("no se pudo quitar {}", ruta.display()),
            &e,
        )),
    }
}

/// Borra el directorio de la versión fallida y, si había uno apartado, lo repone intacto.
fn deshacer_directorio(dir_version: &Path, respaldo: &Path, habia_dir: bool) {
    let fallida = dir_version.with_file_name(format!(
        ".fallida-{}-{}",
        dir_version
            .file_name()
            .and_then(OsStr::to_str)
            .unwrap_or_default(),
        std::process::id()
    ));
    if fs::rename(dir_version, &fallida).is_ok() {
        borrar_dir(&fallida);
    } else {
        borrar_dir(dir_version);
    }
    if habia_dir {
        let _ = fs::rename(respaldo, dir_version);
    }
    if let Some(base) = dir_version.parent() {
        let _ = sincronizar(base);
    }
}

/// Crea `/opt/vanaheim` con modo 0755 si no existe.
fn crear_base(base: &Path) -> Result<(), Fallo> {
    if es_directorio(base) {
        return Ok(());
    }
    DirBuilder::new()
        .recursive(true)
        .mode(0o755)
        .create(base)
        .and_then(|()| fs::set_permissions(base, fs::Permissions::from_mode(0o755)))
        .map_err(|e| Fallo::es(&format!("no se pudo crear {}", base.display()), &e))
}

/// Borra los temporales que pudo dejar una ejecución interrumpida (todos empiezan por `.`).
fn limpiar_temporales(base: &Path) -> Result<(), Fallo> {
    let entradas = fs::read_dir(base)
        .map_err(|e| Fallo::es(&format!("no se pudo leer {}", base.display()), &e))?;
    for e in entradas.flatten() {
        let nombre = e.file_name();
        let Some(nombre) = nombre.to_str() else {
            continue;
        };
        if [
            ".nuevo-",
            ".respaldo-",
            ".fallida-",
            ".actual-",
            ".anterior-",
        ]
        .iter()
        .any(|p| nombre.starts_with(p))
        {
            let ruta = e.path();
            if e.file_type().is_ok_and(|t| t.is_dir()) {
                borrar_dir(&ruta);
            } else {
                let _ = fs::remove_file(&ruta);
            }
        }
    }
    Ok(())
}

/// Borra los directorios de versión que no están en `conservar`.
fn retener(base: &Path, conservar: &[String]) {
    let Ok(entradas) = fs::read_dir(base) else {
        return;
    };
    for e in entradas.flatten() {
        let nombre = e.file_name();
        let Some(nombre) = nombre.to_str() else {
            continue;
        };
        let es_version = Version::analizar(nombre).is_some();
        if es_version
            && !conservar.iter().any(|c| c == nombre)
            && e.file_type().is_ok_and(|t| t.is_dir())
        {
            borrar_dir(&e.path());
        }
    }
}

fn borrar_dir(ruta: &Path) {
    if let Err(e) = fs::remove_dir_all(ruta)
        && e.kind() != io::ErrorKind::NotFound
    {
        eprintln!(
            "vanaheim-instalar: aviso: no se pudo borrar {}: {e}",
            ruta.display()
        );
    }
}

fn existe(ruta: &Path) -> Result<bool, Fallo> {
    match fs::symlink_metadata(ruta) {
        Ok(_) => Ok(true),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(Fallo::es(
            &format!("no se pudo consultar {}", ruta.display()),
            &e,
        )),
    }
}

fn es_directorio(ruta: &Path) -> bool {
    fs::symlink_metadata(ruta).is_ok_and(|m| m.is_dir())
}

/// fsync del directorio, para que los renombrados sobrevivan a un corte de corriente.
fn sincronizar(dir: &Path) -> Result<(), Fallo> {
    File::open(dir)
        .and_then(|f| f.sync_all())
        .map_err(|e| Fallo::es(&format!("no se pudo sincronizar {}", dir.display()), &e))
}

fn lista(unidades: &[String]) -> String {
    if unidades.is_empty() {
        "ninguna".to_string()
    } else {
        unidades.join(", ")
    }
}
