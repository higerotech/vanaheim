//! Lo que una versión instala fuera de `/opt/vanaheim` (T-007, AC-006): cuentas, directorios y definiciones de
//! unidades, sacadas del `deploy/` de su propio paquete.
//!
//! Las definiciones van a `/usr/local/lib`: es la ruta de lo que instala el administrador sin gestor de paquetes, y
//! deja `/etc/systemd/system` para Jeremi. Ahí caben sus drop-ins y un `systemctl mask`, que fallaría si la unidad
//! estuviera en ese mismo directorio.

use std::collections::BTreeMap;
use std::fs::{self, DirBuilder, File, OpenOptions, Permissions};
use std::io::{self, Write};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};

use crate::fallo::Fallo;
use crate::paquete::{Entrada, Tipo};
use crate::systemd::{self, PREFIJO_BINARIOS, es_nombre_de_binario};

/// Raíz de lo que se instala fuera de `/opt/vanaheim`.
const RAIZ: &str = "/usr/local/lib";
/// Directorio de las unidades, dentro de [`RAIZ`].
const UNIDADES: &str = "systemd/system";
/// Límite de memoria de la sesión de vor: va con las unidades (T-004).
const DROPIN_VOR: &str = "user-470.slice.d/50-vanaheim-vor.conf";
/// UID fijo de vor: el drop-in de arriba solo se aplica a este.
const UID_VOR: &str = "470";
/// Controladores de cgroup v2. Sin `memory`, ningún `MemoryMax=` tiene efecto.
const CONTROLADORES: &str = "/sys/fs/cgroup/cgroup.controllers";
const SYSUSERS: &str = "/usr/bin/systemd-sysusers";
const TMPFILES: &str = "/usr/bin/systemd-tmpfiles";

/// Unidades y ficheros que define una versión. Vacío si el paquete no trae ninguna unidad con su binario.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Definiciones {
    /// Unidad (`urd.service`) y los binarios de `bin/` que arranca.
    pub unidades: BTreeMap<String, Vec<String>>,
    /// Ruta relativa a [`RAIZ`] y contenido.
    pub ficheros: BTreeMap<String, Vec<u8>>,
}

impl Definiciones {
    /// Las de un paquete ya validado, antes de extraerlo.
    pub fn del_paquete(entradas: &[Entrada]) -> Definiciones {
        let mut deploy = BTreeMap::new();
        let mut binarios = Vec::new();
        for e in entradas {
            let (Some(ruta), Tipo::Fichero { datos, .. }) = (e.ruta.to_str(), &e.tipo) else {
                continue;
            };
            if let Some(r) = ruta.strip_prefix("deploy/") {
                deploy.insert(r.to_string(), datos.clone());
            } else if let Some(b) = ruta.strip_prefix("bin/") {
                binarios.push(b.to_string());
            }
        }
        Definiciones::nuevas(&deploy, |b| binarios.iter().any(|x| x == b))
    }

    /// Las de una versión instalada. Sin directorio, ninguna.
    pub fn de_version(dir: Option<&Path>) -> Result<Definiciones, Fallo> {
        let Some(dir) = dir else {
            return Ok(Definiciones::default());
        };
        let mut deploy = BTreeMap::new();
        for sub in ["systemd", "systemd/user-470.slice.d", "tmpfiles.d"] {
            let origen = dir.join("deploy").join(sub);
            for nombre in ficheros_de(&origen)? {
                let datos = fs::read(origen.join(&nombre))
                    .map_err(|e| Fallo::es(&format!("no se pudo leer {}", origen.display()), &e))?;
                deploy.insert(format!("{sub}/{nombre}"), datos);
            }
        }
        Ok(Definiciones::nuevas(&deploy, |b| {
            fs::symlink_metadata(dir.join("bin").join(b)).is_ok_and(|m| m.is_file())
        }))
    }

    fn nuevas(
        deploy: &BTreeMap<String, Vec<u8>>,
        hay_binario: impl Fn(&str) -> bool,
    ) -> Definiciones {
        let mut res = Definiciones::default();
        for (ruta, datos) in deploy {
            let Some(unidad) = ruta.strip_prefix("systemd/") else {
                continue;
            };
            if !unidad.ends_with(".service") || !nombre_simple(unidad) {
                continue;
            }
            let binarios = binarios_de(&String::from_utf8_lossy(datos));
            if !binarios.is_empty() && binarios.iter().all(|b| hay_binario(b)) {
                res.ficheros
                    .insert(format!("{UNIDADES}/{unidad}"), datos.clone());
                res.unidades.insert(unidad.to_string(), binarios);
            }
        }
        if res.unidades.is_empty() {
            return res;
        }
        if let Some(datos) = deploy.get(&format!("systemd/{DROPIN_VOR}")) {
            res.ficheros
                .insert(format!("{UNIDADES}/{DROPIN_VOR}"), datos.clone());
        }
        for (ruta, datos) in deploy {
            if ruta.strip_prefix("tmpfiles.d/").is_some_and(es_conf) {
                res.ficheros.insert(ruta.clone(), datos.clone());
            }
        }
        res
    }

    /// Si la versión trae algo que instalar.
    pub fn hay(&self) -> bool {
        !self.unidades.is_empty()
    }

    /// Contenido de la unidad, si la versión la trae.
    pub fn unidad(&self, nombre: &str) -> Option<&Vec<u8>> {
        self.ficheros.get(&format!("{UNIDADES}/{nombre}"))
    }

    /// Los ficheros de tmpfiles.d.
    pub fn tmpfiles(&self) -> Vec<(&String, &Vec<u8>)> {
        self.ficheros
            .iter()
            .filter(|(r, _)| r.starts_with("tmpfiles.d/"))
            .collect()
    }

    /// Ficheros de esta versión que `otra` no trae.
    pub fn sobrantes(&self, otra: &Definiciones) -> Vec<String> {
        self.ficheros
            .keys()
            .filter(|r| !otra.ficheros.contains_key(*r))
            .cloned()
            .collect()
    }

    /// Comprueba que los ficheros que se van a añadir no ocupan el sitio de otros que no puso este programa: en
    /// `/usr/local/lib` puede haber cosas de Jeremi, y se perderían.
    pub fn comprobar_sitio(&self, dejar: &Definiciones) -> Result<(), Fallo> {
        let mut ocupados = Vec::new();
        for relativa in self.sobrantes(dejar) {
            let ruta = Path::new(RAIZ).join(&relativa);
            let libre = match fs::symlink_metadata(&ruta) {
                Err(e) if e.kind() == io::ErrorKind::NotFound => true,
                Err(e) => {
                    return Err(Fallo::es(
                        &format!("no se pudo consultar {}", ruta.display()),
                        &e,
                    ));
                }
                Ok(m) => {
                    m.is_file()
                        && fs::read(&ruta).is_ok_and(|d| Some(&d) == self.ficheros.get(&relativa))
                }
            };
            if !libre {
                ocupados.push(ruta.display().to_string());
            }
        }
        // Una unidad en /usr/lib quedaría tapada por la del paquete. Las de /etc y /run mandan sobre ella y se respetan.
        let nuevas: Vec<String> = self
            .unidades
            .keys()
            .filter(|u| !dejar.unidades.contains_key(*u))
            .cloned()
            .collect();
        let fichas = systemd::fichas(&nuevas).map_err(Fallo::Otro)?;
        ocupados.extend(
            fichas
                .into_values()
                .map(|f| f.fragmento)
                .filter(|f| f.starts_with("/usr/lib/") || f.starts_with("/lib/")),
        );
        if ocupados.is_empty() {
            return Ok(());
        }
        ocupados.sort();
        Err(Fallo::Otro(format!(
            "ya existe, no es de la versión instalada y esta trae otro con el mismo nombre: {}. Muévelo o bórralo y \
             repite la orden",
            ocupados.join(", ")
        )))
    }

    /// Deja en [`RAIZ`] los ficheros de esta versión y quita `sobrantes`. Solo escribe lo que difiere.
    pub fn poner(&self, sobrantes: &[String]) -> Result<(), Fallo> {
        for (relativa, datos) in &self.ficheros {
            escribir(&Path::new(RAIZ).join(relativa), datos)?;
        }
        for relativa in sobrantes {
            quitar(&Path::new(RAIZ).join(relativa))?;
        }
        Ok(())
    }
}

/// Si `fragmento` (`FragmentPath`) es una definición instalada por este programa.
pub fn es_nuestra(fragmento: &str) -> bool {
    Path::new(fragmento).starts_with(Path::new(RAIZ).join(UNIDADES))
}

/// Un nombre que systemd acepta tal cual y sin plantillas (`x@.service`), que no se pueden arrancar.
fn nombre_simple(nombre: &str) -> bool {
    !nombre.starts_with(['.', '-'])
        && nombre
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b":_.-".contains(&b))
}

fn es_conf(nombre: &str) -> bool {
    nombre.ends_with(".conf") && nombre_simple(nombre)
}

/// Nombres de los ficheros regulares de `dir`, en orden. Si no existe, ninguno.
fn ficheros_de(dir: &Path) -> Result<Vec<String>, Fallo> {
    let error = |e: &io::Error| Fallo::es(&format!("no se pudo leer {}", dir.display()), e);
    let entradas = match fs::read_dir(dir) {
        Ok(e) => e,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(error(&e)),
    };
    let mut res = Vec::new();
    for e in entradas {
        let e = e.map_err(|e| error(&e))?;
        if e.file_type().map_err(|e| error(&e))?.is_file()
            && let Some(nombre) = e.file_name().to_str()
        {
            res.push(nombre.to_string());
        }
    }
    res.sort();
    Ok(res)
}

/// Binarios de `/opt/vanaheim/actual/bin/` que arranca una unidad, según las líneas `ExecStart=` de su `[Service]`.
fn binarios_de(texto: &str) -> Vec<String> {
    let mut res: Vec<String> = Vec::new();
    let mut en_service = false;
    for linea in texto.lines().map(str::trim) {
        if linea.starts_with('[') {
            en_service = linea == "[Service]";
            continue;
        }
        let Some((clave, valor)) = linea.split_once('=') else {
            continue;
        };
        if !en_service || clave.trim_end() != "ExecStart" {
            continue;
        }
        // Prefijos de systemd.service(5): `@`, `-`, `:`, `+` y `!`.
        let programa = valor
            .trim_start()
            .trim_start_matches(['@', '-', ':', '+', '!'])
            .split_whitespace()
            .next()
            .unwrap_or_default();
        if let Some(b) = programa.strip_prefix(PREFIJO_BINARIOS)
            && es_nombre_de_binario(b)
            && !res.iter().any(|x| x == b)
        {
            res.push(b.to_string());
        }
    }
    res
}

/// Escribe `ruta` entera o nada (temporal, fsync y `rename(2)`), con modo 0644. Si ya tiene ese contenido, no la toca.
fn escribir(ruta: &Path, datos: &[u8]) -> Result<(), Fallo> {
    let error = |e: io::Error| Fallo::es(&format!("no se pudo escribir {}", ruta.display()), &e);
    let temporal = temporal_de(ruta);
    // Un corte de luz pudo dejar el temporal de una orden anterior.
    let _ = fs::remove_file(&temporal);
    if fs::symlink_metadata(ruta).is_ok_and(|m| m.is_file())
        && fs::read(ruta).is_ok_and(|d| d == datos)
    {
        return Ok(());
    }
    let padre = ruta.parent().unwrap_or(Path::new(RAIZ));
    crear_directorios(padre).map_err(error)?;
    let resultado = (|| {
        let mut f = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o644)
            .open(&temporal)?;
        f.write_all(datos)?;
        f.set_permissions(Permissions::from_mode(0o644))?;
        f.sync_all()?;
        fs::rename(&temporal, ruta)?;
        File::open(padre)?.sync_all()
    })();
    resultado.map_err(|e| {
        let _ = fs::remove_file(&temporal);
        error(e)
    })
}

/// Quita `ruta` si existe y, si era el drop-in de vor y su directorio queda vacío, también el directorio.
fn quitar(ruta: &Path) -> Result<(), Fallo> {
    let _ = fs::remove_file(temporal_de(ruta));
    match fs::remove_file(ruta) {
        Ok(()) => {}
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(()),
        Err(e) => {
            return Err(Fallo::es(
                &format!("no se pudo quitar {}", ruta.display()),
                &e,
            ));
        }
    }
    if let Some(padre) = ruta.parent() {
        let _ = File::open(padre).and_then(|f| f.sync_all());
        if ruta.ends_with(DROPIN_VOR) {
            let _ = fs::remove_dir(padre);
        }
    }
    Ok(())
}

/// Temporal al lado de `ruta`: empieza por `.`, así que ni systemd ni tmpfiles lo leen.
fn temporal_de(ruta: &Path) -> PathBuf {
    let nombre = ruta
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned();
    ruta.with_file_name(format!(".vanaheim-{nombre}.tmp"))
}

/// Crea los directorios que falten, con modo 0755 sea cual sea la umask. Los que ya existen no se tocan.
fn crear_directorios(dir: &Path) -> io::Result<()> {
    if dir.is_dir() {
        return Ok(());
    }
    if let Some(padre) = dir.parent() {
        crear_directorios(padre)?;
    }
    DirBuilder::new().mode(0o755).create(dir)?;
    fs::set_permissions(dir, Permissions::from_mode(0o755))
}

/// Lo que tiene que cumplir el Pi antes de instalar servicios (código 8). No cambia nada.
pub fn comprobar_sistema() -> Result<(), Fallo> {
    let leer = |ruta: &str| {
        fs::read_to_string(ruta).map_err(|e| Fallo::es(&format!("no se pudo leer {ruta}"), &e))
    };
    let controladores = match fs::read_to_string(CONTROLADORES) {
        Ok(t) => t,
        Err(e) if e.kind() == io::ErrorKind::NotFound => String::new(),
        Err(e) => return Err(Fallo::es(&format!("no se pudo leer {CONTROLADORES}"), &e)),
    };
    if !controladores.split_whitespace().any(|c| c == "memory") {
        return Err(Fallo::Precondicion(format!(
            "falta el controlador memory en {CONTROLADORES}: los límites de memoria de los servicios no se aplicarían. \
             Ejecuta `vanaheim-instalar --preparar` y reinicia"
        )));
    }
    let passwd = leer("/etc/passwd")?;
    if !cuentas(&passwd).any(|(nombre, _)| nombre == "jalcala") {
        return Err(Fallo::Precondicion(
            "no existe la cuenta jalcala: systemd-sysusers la crearía como cuenta de sistema"
                .into(),
        ));
    }
    if !vor_en_su_uid(&passwd).map_err(Fallo::Precondicion)?
        && let Some((grupo, _)) =
            cuentas(&leer("/etc/group")?).find(|(n, gid)| *gid == UID_VOR && *n != "vor")
    {
        // Con el GID ocupado, systemd-sysusers terminaría con 0 y crearía a vor con otro UID: habría que borrarlo a
        // mano. Se avisa antes de crearlo.
        return Err(Fallo::Precondicion(format!(
            "el GID {UID_VOR} es del grupo {grupo}, y vor lo necesita junto con el UID {UID_VOR}"
        )));
    }
    Ok(())
}

/// Nombre y número (UID o GID, el tercer campo) de cada línea de `/etc/passwd` o `/etc/group`.
fn cuentas(texto: &str) -> impl Iterator<Item = (&str, &str)> {
    texto.lines().filter_map(|l| {
        let mut campos = l.split(':');
        Some((campos.next()?, campos.nth(1)?))
    })
}

/// `true` si vor existe con el UID 470, `false` si no existe. Error si tiene otro UID o el 470 es de otra cuenta.
fn vor_en_su_uid(passwd: &str) -> Result<bool, String> {
    let mut existe = false;
    for (nombre, uid) in cuentas(passwd) {
        match (nombre == "vor", uid == UID_VOR) {
            (true, true) => existe = true,
            (true, false) => {
                return Err(format!(
                    "vor existe con el UID {uid} y tiene que ser el {UID_VOR}: su límite de memoria no se aplicaría. \
                     Borra a mano la cuenta vor, libera el {UID_VOR} y repite la orden"
                ));
            }
            (false, true) => {
                return Err(format!(
                    "el UID {UID_VOR} es de la cuenta {nombre} y tiene que ser de vor"
                ));
            }
            (false, false) => {}
        }
    }
    Ok(existe)
}

/// Crea las cuentas y los directorios con el sysusers.d y el tmpfiles.d de `dir`, y comprueba que vor quedó en el 470.
/// No instala ningún fichero: si algo falla, lo que hay sigue igual, salvo las cuentas y directorios ya creados.
pub fn crear_cuentas_y_directorios(dir: &Path) -> Result<(), Fallo> {
    let confs = |sub: &str| -> Result<Vec<String>, Fallo> {
        let d = dir.join("deploy").join(sub);
        Ok(ficheros_de(&d)?
            .into_iter()
            .filter(|n| es_conf(n))
            .map(|n| d.join(n).to_string_lossy().into_owned())
            .collect())
    };
    let sysusers = confs("sysusers.d")?;
    if !sysusers.is_empty() {
        let args: Vec<&str> = sysusers.iter().map(String::as_str).collect();
        systemd::correr(SYSUSERS, &args).map_err(Fallo::Otro)?;
    }
    let passwd = fs::read_to_string("/etc/passwd")
        .map_err(|e| Fallo::es("no se pudo leer /etc/passwd", &e))?;
    if !vor_en_su_uid(&passwd).map_err(Fallo::Precondicion)? {
        return Err(Fallo::Precondicion(format!(
            "systemd-sysusers no creó la cuenta vor con el UID {UID_VOR}"
        )));
    }
    aplicar_tmpfiles(&confs("tmpfiles.d")?)
}

/// Crea los directorios de los ficheros de tmpfiles.d, dados por su ruta absoluta.
fn aplicar_tmpfiles(rutas: &[String]) -> Result<(), Fallo> {
    if rutas.is_empty() {
        return Ok(());
    }
    let mut args = vec!["--create"];
    args.extend(rutas.iter().map(String::as_str));
    systemd::correr(TMPFILES, &args)
        .map(|_| ())
        .map_err(Fallo::Otro)
}

/// Vuelve a aplicar el tmpfiles.d ya instalado de `d`, al volver a una versión. Un fallo solo se avisa: si a un
/// servicio le falta un directorio, lo dirá su comprobación de salud.
pub fn reponer_directorios(d: &Definiciones) {
    let rutas: Vec<String> = d
        .tmpfiles()
        .iter()
        .map(|(r, _)| format!("{RAIZ}/{r}"))
        .collect();
    if let Err(f) = aplicar_tmpfiles(&rutas) {
        eprintln!("vanaheim-instalar: aviso: {f}");
    }
}

#[cfg(test)]
mod pruebas {
    use super::{Definiciones, binarios_de, cuentas, nombre_simple, vor_en_su_uid};
    use std::collections::BTreeMap;

    #[test]
    fn binarios_de_una_unidad() {
        let u = |exec: &str| format!("[Unit]\nDescription=x\n[Service]\n{exec}\n[Install]\n");
        for exec in [
            "ExecStart=/opt/vanaheim/actual/bin/urd",
            "ExecStart = /opt/vanaheim/actual/bin/urd --modo b",
            "ExecStart=-/opt/vanaheim/actual/bin/urd",
        ] {
            assert_eq!(binarios_de(&u(exec)), ["urd"], "{exec}");
        }
        for exec in [
            "",
            "ExecStart=",
            "ExecStart=/usr/bin/urd /opt/vanaheim/actual/bin/urd",
            "ExecStart=/opt/vanaheim/actual/bin/../urd",
            "ExecStartPre=/opt/vanaheim/actual/bin/urd",
            "#ExecStart=/opt/vanaheim/actual/bin/urd",
        ] {
            assert!(binarios_de(&u(exec)).is_empty(), "{exec}");
        }
        assert!(binarios_de("[Unit]\nExecStart=/opt/vanaheim/actual/bin/urd\n").is_empty());
    }

    #[test]
    fn solo_lo_que_trae_su_binario() {
        let unidad =
            |b: &str| format!("[Service]\nExecStart=/opt/vanaheim/actual/bin/{b}\n").into_bytes();
        let deploy = BTreeMap::from([
            ("systemd/urd.service".to_string(), unidad("urd")),
            ("systemd/gna.service".to_string(), unidad("gna")),
            ("systemd/p@.service".to_string(), unidad("urd")),
            (
                "systemd/user-470.slice.d/50-vanaheim-vor.conf".to_string(),
                b"[Slice]\n".to_vec(),
            ),
            ("tmpfiles.d/vanaheim.conf".to_string(), b"d /x\n".to_vec()),
        ]);
        let d = Definiciones::nuevas(&deploy, |b| b == "urd");
        assert_eq!(
            d.unidades,
            BTreeMap::from([("urd.service".to_string(), vec!["urd".to_string()])])
        );
        assert_eq!(
            d.ficheros.keys().collect::<Vec<_>>(),
            [
                "systemd/system/urd.service",
                "systemd/system/user-470.slice.d/50-vanaheim-vor.conf",
                "tmpfiles.d/vanaheim.conf"
            ]
        );
        // Sin ninguna unidad instalable no se instala nada, tampoco el drop-in ni el tmpfiles.d.
        assert_eq!(
            Definiciones::nuevas(&deploy, |_| false),
            Definiciones::default()
        );
    }

    #[test]
    fn nombres() {
        for n in ["urd.service", "vanaheim-t007-fuera.service"] {
            assert!(nombre_simple(n), "{n}");
        }
        for n in [
            ".x.service",
            "-x.service",
            "a b.service",
            "a@.service",
            "a/b.service",
        ] {
            assert!(!nombre_simple(n), "{n}");
        }
    }

    #[test]
    fn uid_de_vor() {
        assert_eq!(vor_en_su_uid("root:x:0:0::/:/bin/sh\n"), Ok(false));
        assert_eq!(vor_en_su_uid("vor:x:470:470::/:/bin/sh\n"), Ok(true));
        for malo in ["vor:x:471:470::/:/bin/sh\n", "otra:x:470:9::/:/bin/sh\n"] {
            assert!(
                vor_en_su_uid(malo).is_err_and(|m| m.contains("470")),
                "{malo}"
            );
        }
        // El grupo lleva el GID en el mismo campo que el UID de passwd.
        assert_eq!(
            cuentas("ajeno:x:470:\n").collect::<Vec<_>>(),
            [("ajeno", "470")]
        );
    }
}
