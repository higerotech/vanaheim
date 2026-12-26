//! Lo que el instalador necesita de systemd: qué unidades activas arrancan un binario de `/opt/vanaheim/actual/bin/`,
//! reiniciarlas y observar su estado. Siempre con `/usr/bin/systemctl` por ruta absoluta y argv fijo, sin shell.

use std::collections::{BTreeMap, HashMap};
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
}

fn systemctl(args: &[&str]) -> Result<String, String> {
    let salida = Command::new(SYSTEMCTL)
        .args(args)
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("no se pudo ejecutar {SYSTEMCTL}: {e}"))?;
    if !salida.status.success() {
        return Err(format!(
            "systemctl {} terminó con {}: {}",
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

/// Reinicia las unidades. Antes limpia su estado `failed`: una versión mala puede haberlas dejado sin arranques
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
