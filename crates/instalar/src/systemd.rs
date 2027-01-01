//! Lo que el instalador necesita de systemd: qué unidades activas arrancan un binario de `/opt/vanaheim/actual/bin/`,
//! habilitarlas, pararlas, reiniciarlas y observar su estado. Siempre por ruta absoluta y sin shell.

use std::collections::{BTreeMap, HashMap};
use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};

/// systemctl por ruta absoluta: el instalador corre como root y no busca programas en el PATH.
const SYSTEMCTL: &str = "/usr/bin/systemctl";
/// Prefijo del programa de las unidades de Vanaheim (`ExecStart=/opt/vanaheim/actual/bin/<binario>`).
pub const PREFIJO_BINARIOS: &str = "/opt/vanaheim/actual/bin/";

/// Estado de una unidad, tal como lo da `systemctl show`.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Observacion {
    /// `ActiveState`.
    pub activa: String,
    /// `SubState`.
    pub sub: String,
    /// `InvocationID`.
    pub invocacion: String,
    /// `NRestarts`.
    pub reinicios: String,
    /// `MainPID`; 0 si no corre.
    pub principal: String,
}

fn systemctl(args: &[&str]) -> Result<String, String> {
    correr(SYSTEMCTL, args)
}

/// Ejecuta un programa del sistema por su ruta absoluta y devuelve su stdout; si no termina con 0, el error lleva su
/// stderr. Va en su propio grupo de procesos: un Ctrl-C o el corte de la sesión ssh llegan al grupo entero de la
/// terminal, y lo matarían a medias aunque el instalador los ignore.
pub fn correr(programa: &str, args: &[&str]) -> Result<String, String> {
    let salida = Command::new(programa)
        .args(args)
        .stdin(Stdio::null())
        .process_group(0)
        .output()
        .map_err(|e| format!("no se pudo ejecutar {programa}: {e}"))?;
    if !salida.status.success() {
        return Err(format!(
            "{programa} {} terminó con {}: {}",
            args.join(" "),
            salida.status,
            String::from_utf8_lossy(&salida.stderr).trim()
        ));
    }
    Ok(String::from_utf8_lossy(&salida.stdout).into_owned())
}

/// `(unidad, binario)` de cada unidad de servicio activa cuyo `ExecStart` tiene como programa
/// `/opt/vanaheim/actual/bin/<binario>`, con o sin argumentos.
pub fn activas_con_binario() -> Result<Vec<(String, String)>, String> {
    let lista = systemctl(&[
        "list-units",
        "--type=service",
        "--state=active",
        "--no-legend",
        "--plain",
        "--no-pager",
    ])?;
    let unidades: Vec<&str> = lista
        .lines()
        .filter_map(|l| l.split_whitespace().next())
        .filter(|u| u.ends_with(".service"))
        .collect();
    if unidades.is_empty() {
        return Ok(Vec::new());
    }
    let mut args = vec!["show", "-p", "Id", "-p", "ExecStart", "--"];
    args.extend(unidades);
    Ok(binarios_de_show(&systemctl(&args)?))
}

/// Lo que systemd sabe de una unidad, esté o no instalada.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Ficha {
    /// `LoadState`: `loaded`, `not-found`, `masked`...
    pub carga: String,
    /// `ActiveState`.
    pub activa: String,
    /// `UnitFileState`: `enabled`, `disabled`...
    pub fichero: String,
    /// `InvocationID`.
    pub invocacion: String,
    /// `FragmentPath`.
    pub fragmento: String,
}

impl Ficha {
    /// En marcha, también mientras systemd la está rearrancando.
    pub fn corre(&self) -> bool {
        matches!(self.activa.as_str(), "active" | "activating" | "reloading")
    }

    /// Enmascarada (enlace a `/dev/null`).
    pub fn enmascarada(&self) -> bool {
        self.carga == "masked"
    }

    /// Si hay una definición que cargar o un enlace que la enmascara.
    pub fn existe(&self) -> bool {
        self.carga != "not-found" && !self.carga.is_empty()
    }
}

/// Ficha de cada unidad. Una que no existe sale con `not-found`.
pub fn fichas(unidades: &[String]) -> Result<HashMap<String, Ficha>, String> {
    // Sin unidades, `systemctl show` describiría el propio gestor.
    if unidades.is_empty() {
        return Ok(HashMap::new());
    }
    let mut args = vec![
        "show",
        "-p",
        "Id",
        "-p",
        "LoadState",
        "-p",
        "ActiveState",
        "-p",
        "UnitFileState",
        "-p",
        "InvocationID",
        "-p",
        "FragmentPath",
        "--",
    ];
    args.extend(unidades.iter().map(String::as_str));
    let mut res = HashMap::new();
    for bloque in bloques(&systemctl(&args)?) {
        let valor = |k: &str| {
            bloque
                .get(k)
                .and_then(|v| v.first())
                .cloned()
                .unwrap_or_default()
        };
        res.insert(
            valor("Id"),
            Ficha {
                carga: valor("LoadState"),
                activa: valor("ActiveState"),
                fichero: valor("UnitFileState"),
                invocacion: valor("InvocationID"),
                fragmento: valor("FragmentPath"),
            },
        );
    }
    Ok(res)
}

/// `systemctl <orden> <unidades>`; sin unidades no hace nada (sin argumentos sería un error de uso).
fn con_unidades(orden: &[&str], unidades: &[String]) -> Result<(), String> {
    if unidades.is_empty() {
        return Ok(());
    }
    let mut args = orden.to_vec();
    args.push("--");
    args.extend(unidades.iter().map(String::as_str));
    systemctl(&args).map(|_| ())
}

/// Vuelve a leer las definiciones.
pub fn recargar() -> Result<(), String> {
    systemctl(&["daemon-reload"]).map(|_| ())
}

/// Habilita las unidades, sin arrancarlas ni recargar.
pub fn habilitar(unidades: &[String]) -> Result<(), String> {
    con_unidades(&["enable", "--no-reload"], unidades)
}

/// Para las unidades y las deshabilita, sin recargar. Su definición tiene que seguir instalada.
pub fn retirar(unidades: &[String]) -> Result<(), String> {
    con_unidades(&["stop"], unidades)?;
    con_unidades(&["disable", "--no-reload"], unidades)
}

/// Olvida el estado `failed`: una unidad que falló seguiría cargada después de quitar su definición.
pub fn olvidar_fallos(unidades: &[String]) {
    // Falla si alguna ya no está cargada, que es lo que se busca.
    for u in unidades {
        let _ = con_unidades(&["reset-failed"], std::slice::from_ref(u));
    }
}

/// Reinicia las unidades, o las arranca si estaban paradas. Antes limpia su estado `failed`: una versión mala puede haberlas dejado sin arranques
/// (`start-limit-hit`), y la vuelta atrás tiene que poder rearrancarlas.
pub fn reiniciar(unidades: &[String]) -> Result<(), String> {
    // Sin unidades no se llama a systemctl: `restart` sin argumentos es un error de uso.
    if unidades.is_empty() {
        return Ok(());
    }
    let mut args = vec!["reset-failed", "--"];
    args.extend(unidades.iter().map(String::as_str));
    // Puede fallar si alguna no está en failed según la versión de systemd; el restart de abajo es lo que cuenta.
    let _ = systemctl(&args);
    args[0] = "restart";
    systemctl(&args).map(|_| ())
}

/// Estado actual de las unidades.
pub fn estado(unidades: &[String]) -> Result<HashMap<String, Observacion>, String> {
    // Sin unidades, `systemctl show` describiría el propio gestor.
    if unidades.is_empty() {
        return Ok(HashMap::new());
    }
    let mut args = vec![
        "show",
        "-p",
        "Id",
        "-p",
        "ActiveState",
        "-p",
        "SubState",
        "-p",
        "InvocationID",
        "-p",
        "NRestarts",
        "-p",
        "MainPID",
        "--",
    ];
    args.extend(unidades.iter().map(String::as_str));
    let salida = systemctl(&args)?;
    let mut res = HashMap::new();
    for bloque in bloques(&salida) {
        let Some(id) = bloque.get("Id").and_then(|v| v.first()) else {
            continue;
        };
        let valor = |k: &str| {
            bloque
                .get(k)
                .and_then(|v| v.first())
                .cloned()
                .unwrap_or_default()
        };
        res.insert(
            id.clone(),
            Observacion {
                activa: valor("ActiveState"),
                sub: valor("SubState"),
                invocacion: valor("InvocationID"),
                reinicios: valor("NRestarts"),
                principal: valor("MainPID"),
            },
        );
    }
    Ok(res)
}

/// Bloques de `systemctl show` de varias unidades (separados por una línea vacía): `{clave: [valores]}`.
fn bloques(salida: &str) -> Vec<BTreeMap<String, Vec<String>>> {
    let mut res = Vec::new();
    let mut actual: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for linea in salida.lines() {
        if linea.trim().is_empty() {
            if !actual.is_empty() {
                res.push(std::mem::take(&mut actual));
            }
            continue;
        }
        if let Some((k, v)) = linea.split_once('=') {
            actual.entry(k.to_string()).or_default().push(v.to_string());
        }
    }
    if !actual.is_empty() {
        res.push(actual);
    }
    res
}

/// `(unidad, binario)` a partir de `systemctl show -p Id -p ExecStart`. Cada `ExecStart` es de la forma
/// `{ path=/opt/vanaheim/actual/bin/uno ; argv[]=/opt/vanaheim/actual/bin/uno --modo b ; ... }`.
fn binarios_de_show(salida: &str) -> Vec<(String, String)> {
    let mut res = Vec::new();
    for bloque in bloques(salida) {
        let Some(id) = bloque.get("Id").and_then(|v| v.first()) else {
            continue;
        };
        for exec in bloque.get("ExecStart").into_iter().flatten() {
            // Solo el `path=` con el que empieza cada bloque `{ ... }`: un argumento como
            // `--datos-path=/opt/vanaheim/actual/bin/x` de una unidad ajena no la convierte en unidad de Vanaheim.
            for comando in exec.split("{ ").skip(1) {
                let Some(resto) = comando.strip_prefix("path=") else {
                    continue;
                };
                let programa = resto.split([' ', ';', '}']).next().unwrap_or_default();
                if let Some(binario) = programa.strip_prefix(PREFIJO_BINARIOS)
                    && es_nombre_de_binario(binario)
                {
                    res.push((id.clone(), binario.to_string()));
                }
            }
        }
    }
    res.sort();
    res.dedup();
    res
}

/// Un nombre de fichero simple de `bin/`: sin `/` y distinto de `.` y `..`.
pub fn es_nombre_de_binario(nombre: &str) -> bool {
    !nombre.is_empty() && !nombre.contains('/') && nombre != "." && nombre != ".."
}

#[cfg(test)]
mod pruebas {
    use super::{binarios_de_show, bloques, es_nombre_de_binario};

    #[test]
    fn binarios_de_las_unidades() {
        let salida = "Id=prueba-t003-uno.service\n\
ExecStart={ path=/opt/vanaheim/actual/bin/uno ; argv[]=/opt/vanaheim/actual/bin/uno ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }\n\
\n\
Id=prueba-t003-unob.service\n\
ExecStart={ path=/opt/vanaheim/actual/bin/uno ; argv[]=/opt/vanaheim/actual/bin/uno --modo b ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }\n\
\n\
Id=prueba-t003-ajena.service\n\
ExecStart={ path=/usr/local/bin/prueba-t003-ajena ; argv[]=/usr/local/bin/prueba-t003-ajena ; ignore_errors=no }\n\
\n\
Id=dbus.service\n\
ExecStart=\n\
\n\
Id=disfrazada.service\n\
ExecStart={ path=/usr/bin/otra ; argv[]=/usr/bin/otra --datos-path=/opt/vanaheim/actual/bin/uno ; ignore_errors=no }\n\
\n\
Id=rara.service\n\
ExecStart={ path=/opt/vanaheim/actual/bin/sub/dir ; argv[]=x }\n";
        assert_eq!(
            binarios_de_show(salida),
            vec![
                ("prueba-t003-uno.service".to_string(), "uno".to_string()),
                ("prueba-t003-unob.service".to_string(), "uno".to_string()),
            ]
        );
    }

    #[test]
    fn bloques_de_show() {
        let b = bloques("Id=a.service\nActiveState=active\n\nId=b.service\nActiveState=failed\n");
        assert_eq!(b.len(), 2);
        assert_eq!(b[1].get("ActiveState"), Some(&vec!["failed".to_string()]));
    }

    #[test]
    fn nombres_de_binario() {
        assert!(es_nombre_de_binario("vanaheimd"));
        for n in ["", ".", "..", "a/b"] {
            assert!(!es_nombre_de_binario(n), "{n:?}");
        }
    }
}
