//! Las dos órdenes: instalar una versión verificada y volver a la anterior.
//!
//! Disposición en disco (ADR-0001): `/opt/vanaheim/X.Y.Z/` por versión, y los enlaces simbólicos `actual` y
//! `anterior`. Un enlace se cambia siempre creando uno nuevo con nombre temporal y renombrándolo encima del viejo
//! (`rename(2)` es atómico): quien lea `/opt/vanaheim/actual/...` ve la versión vieja o la nueva, nunca un hueco.
//!
//! Orden de las comprobaciones: nada se escribe hasta que la firma, el nombre, la suma y la versión están
//! verificados (códigos 3 y 5 sin tocar nada). El paquete se valida entero en memoria antes de extraerlo (código 4).
//!
//! Cortes de luz: antes de cambiar enlaces, directorios o unidades se guarda en [`MARCA`] cómo estaba todo, y se quita
//! al terminar. Una orden que la encuentra deshace primero la que quedó a medias, con la misma función que la vuelta
//! atrás, y después hace lo suyo.

use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsStr;
use std::fs::{self, DirBuilder, File, TryLockError};
use std::io::{self, Read, Write};
use std::os::unix::fs::{DirBuilderExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::AtomicBool;

use signal_hook::consts::{SIGHUP, SIGINT, SIGTERM};

use crate::args::Orden;
use crate::fallo::Fallo;
use crate::paquete;
use crate::salud::{self, Insanas};
use crate::systemd::{self, Ficha};
use crate::unidades::{self, Definiciones};
use crate::verificar;
use crate::version::Version;

/// Directorio de las versiones instaladas.
const BASE: &str = "/opt/vanaheim";
/// Marca de una orden sin terminar, dentro de [`BASE`].
const MARCA: &str = ".en-curso";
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
#[derive(Debug, Clone, PartialEq, Eq)]
struct Enlaces {
    /// Destino tal cual de `actual` y su versión, si existe.
    actual: Option<(PathBuf, Version)>,
    /// Destino tal cual de `anterior` y su versión, si existe.
    anterior: Option<(PathBuf, Version)>,
}

/// Versión a la que apunta un enlace de `base`, si apunta a `X.Y.Z` dentro de `base`.
fn version_del_destino(base: &Path, destino: &Path) -> Option<Version> {
    destino
        .file_name()
        .and_then(OsStr::to_str)
        .and_then(Version::analizar)
        .filter(|_| {
            destino
                .parent()
                .is_none_or(|p| p.as_os_str().is_empty() || p == base)
        })
}

/// Lee un enlace de `base`. Un enlace que no existe es `None`; uno que no apunta a `X.Y.Z` es un error.
fn leer_enlace(base: &Path, nombre: &str) -> Result<Option<(PathBuf, Version)>, Fallo> {
    let ruta = base.join(nombre);
    match fs::read_link(&ruta) {
        Ok(destino) => match version_del_destino(base, &destino) {
            Some(v) => Ok(Some((destino, v))),
            None => Err(Fallo::Otro(format!(
                "{} apunta a {}, que no es una versión de {BASE}",
                ruta.display(),
                destino.display()
            ))),
        },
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

    // 2. Versión (códigos 0 y 5), todavía sin tocar nada. Si una orden anterior quedó a medias, la versión que cuenta
    // es la que había antes de ella: los enlaces pueden apuntar ya a la que no se terminó de instalar.
    let pendiente = Marca::leer(base)?;
    let enlaces = match &pendiente {
        Some(m) if !m.limpieza => m.enlaces.clone(),
        _ => leer_enlaces(base)?,
    };
    if let Some((_, instalada)) = &enlaces.actual {
        if version == *instalada {
            let Some(m) = &pendiente else {
                // Un corte antes de escribir la marca pudo dejar un paquete a medio extraer.
                if let Err(f) = limpiar_temporales(base) {
                    eprintln!("vanaheim-instalar: aviso: {f}");
                }
                return Ok(format!(
                    "la versión {version} ya es la actual; no hay nada que hacer"
                ));
            };
            proteger_de_senales();
            let recuperadas = cerrar(base, m)?;
            vigilar_recuperadas(&recuperadas, &version)?;
            return Ok(format!(
                "la versión {version} ya es la actual; se recogió la orden anterior, que quedó a medias"
            ));
        }
        if version < *instalada && !forzar_version {
            return Err(Fallo::Inferior(format!(
                "la versión {version} es inferior a la actual {instalada}; para instalarla, --forzar-version"
            )));
        }
    }

    // 3. Paquete (código 4): se valida entero en memoria. Si trae servicios, el Pi tiene que poder con ellos (código 8).
    let entradas = paquete::leer(&tar_gz)?;
    drop(tar_gz);
    let ir = Definiciones::del_paquete(&entradas);
    if ir.hay() {
        unidades::comprobar_sistema()?;
    }

    // 4. A partir de aquí se escribe. Un Ctrl-C o un corte de la sesión ssh ya no interrumpen la orden: dejarían una
    // versión a medias o sin comprobar su salud.
    proteger_de_senales();
    if let Some(m) = &pendiente {
        cerrar(base, m)?;
    }
    // Antes de escribir nada, y con la orden anterior ya recogida: lo que ella puso no es de otro.
    let dejar = Definiciones::de_version(dir_de(base, &enlaces.actual).as_deref())?;
    ir.comprobar_sitio(&dejar)?;
    crear_base(base)?;
    limpiar_temporales(base)?;
    let nuevo = base.join(format!(".nuevo-{version}"));
    let preparado = paquete::extraer(&entradas, &nuevo)
        .map_err(|e| {
            Fallo::es(
                &format!("no se pudo extraer el paquete en {}", nuevo.display()),
                &e,
            )
        })
        .and_then(|()| {
            // Cuentas y directorios antes de cambiar nada más: si fallan, la versión en marcha sigue igual.
            if ir.hay() {
                unidades::crear_cuentas_y_directorios(&nuevo)?;
            }
            let habia_dir = existe(&base.join(version.to_string()))?;
            let marca = Marca::nueva(
                base,
                Cambio::Instalar,
                (version, &nuevo),
                habia_dir,
                enlaces,
                (&dejar, &ir),
            )?;
            marca.escribir(base)?;
            Ok(marca)
        });
    drop(entradas);
    let mut marca = match preparado {
        Ok(p) => p,
        Err(f) => {
            borrar_dir(&nuevo);
            return Err(f);
        }
    };

    // 5. La versión en su sitio, los enlaces, las unidades y su salud. Si algo falla, todo vuelve a como estaba.
    let resultado = colocar(base, &marca, &nuevo)
        .and_then(|()| enlazar(base, &marca))
        .and_then(|()| cambiar_unidades(&marca, &dejar, &ir))
        .and_then(|unidades| {
            arrancar(&unidades, false).map_err(|i| Fallo::Salud(i.causa))?;
            Ok(unidades)
        });
    let reiniciadas = match resultado {
        Ok(u) => u,
        Err(f) => return Err(revertir(base, &marca, f)),
    };

    // 6. Hecho. La marca pasa a decir que solo falta limpiar: un corte desde aquí ya no deshace la versión.
    marca.limpieza = true;
    if marca.escribir(base).is_err() {
        let _ = quitar_marca(base);
    }
    if let Err(f) = limpieza(base) {
        eprintln!("vanaheim-instalar: aviso: {f}");
    }
    Ok(format!(
        "instalada la versión {version} (anterior: {}); {}",
        nombre_de(&marca.enlaces.actual),
        marca.resumen(&reiniciadas)
    ))
}

fn volver(base: &Path) -> Result<String, Fallo> {
    if let Some(m) = Marca::leer(base)? {
        proteger_de_senales();
        let recuperadas = cerrar(base, &m)?;
        if m.cambio == Cambio::Instalar && !m.limpieza {
            // Lo que se pide es dejar la versión que quedó a medias, y eso ya está hecho.
            let Some((_, previa)) = &m.enlaces.actual else {
                return Err(Fallo::SinAnterior(format!(
                    "la instalación de la versión {} quedó a medias y se deshizo; no hay versión anterior a la que volver",
                    m.version
                )));
            };
            vigilar_recuperadas(&recuperadas, previa)?;
            return Ok(format!(
                "la instalación de la versión {} quedó a medias; se volvió a la versión {previa}",
                m.version
            ));
        }
    }
    let enlaces = leer_enlaces(base)?;
    let Some((_, v_anterior)) = enlaces.anterior.clone() else {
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
    if enlaces.actual.is_none() {
        return Err(Fallo::Otro(format!(
            "{BASE}/actual no existe; no hay versión actual de la que volver"
        )));
    }
    let dejar = Definiciones::de_version(dir_de(base, &enlaces.actual).as_deref())?;
    let ir = Definiciones::de_version(Some(&dir_anterior))?;
    ir.comprobar_sitio(&dejar)?;
    let marca = Marca::nueva(
        base,
        Cambio::Volver,
        (v_anterior, &dir_anterior),
        true,
        enlaces,
        (&dejar, &ir),
    )?;
    proteger_de_senales();
    marca.escribir(base)?;
    let cambio = enlazar(base, &marca).and_then(|()| cambiar_unidades(&marca, &dejar, &ir));
    let reiniciadas = match cambio {
        Ok(u) => u,
        Err(f) => return Err(revertir(base, &marca, f)),
    };
    let salud = arrancar(&reiniciadas, true);
    // Sin vanaheimd, Vör se queda sin datos: la vuelta se deshace (T-081).
    if let Err(Insanas {
        causa,
        vanaheimd: true,
    }) = salud
    {
        return Err(revertir(base, &marca, Fallo::Salud(causa)));
    }
    // Aunque otra unidad no quede sana, la vuelta está hecha y no se deshace (T-003).
    quitar_marca(base)?;
    match salud {
        Ok(()) => Ok(format!(
            "actual: {}, anterior: {}; {}",
            marca.version,
            nombre_de(&marca.enlaces.actual),
            marca.resumen(&reiniciadas)
        )),
        Err(i) => Err(Fallo::Salud(format!(
            "se volvió a la versión {}, pero no pasó la comprobación de salud: {}",
            marca.version, i.causa
        ))),
    }
}

/// Qué orden dejó la marca.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Cambio {
    Instalar,
    Volver,
}

/// Qué hace una orden con una unidad.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Rol {
    /// Solo la trae la versión a la que se va: se habilita y se arranca.
    Nueva,
    /// Solo la trae la versión que se deja: se para, se deshabilita y se quita.
    Retirada,
    /// La traen las dos: se reinicia si corre y cambió.
    Comun,
    /// Instalada a mano: solo se reinicia si corre y cambió su binario (T-003).
    Ajena,
    /// Jeremi la enmascaró: no se toca.
    Enmascarada,
}

/// Una unidad tal como estaba antes de la orden.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Previa {
    nombre: String,
    rol: Rol,
    corria: bool,
    habilitada: bool,
    /// Si entre las dos versiones cambia su definición o alguno de sus binarios.
    cambia: bool,
    invocacion: String,
}

/// Lo que hace falta para deshacer una orden. Se guarda en `/opt/vanaheim/.en-curso` antes de cambiar nada y se quita
/// al terminar: si está al empezar otra, la anterior se cortó a medias (corte de luz, SIGKILL) y se deshace primero.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Marca {
    cambio: Cambio,
    /// La versión nueva ya quedó instalada y sana: solo falta borrar lo que sobra.
    limpieza: bool,
    /// Versión a la que va la orden.
    version: Version,
    /// Si su directorio ya existía (se aparta intacto).
    habia_dir: bool,
    /// Los enlaces antes de la orden.
    enlaces: Enlaces,
    /// Ficheros que instala la versión nueva y no traía la que se deja.
    sobrantes: Vec<String>,
    unidades: Vec<Previa>,
}

/// Primera línea de la marca: cambia si cambia su formato.
const FORMATO: &str = "formato 1";

impl Marca {
    /// Apunta cómo está todo antes de ir a `version`, cuyo contenido está ahora en `nuevo`.
    fn nueva(
        base: &Path,
        cambio: Cambio,
        (version, nuevo): (Version, &Path),
        habia_dir: bool,
        enlaces: Enlaces,
        (dejar, ir): (&Definiciones, &Definiciones),
    ) -> Result<Marca, Fallo> {
        let viejo = dir_de(base, &enlaces.actual);
        let otro_binario = |b: &String| {
            viejo
                .as_ref()
                .is_none_or(|v| !mismos_bytes(&v.join("bin").join(b), &nuevo.join("bin").join(b)))
        };
        // Los binarios que arranca de verdad cada unidad activa, y los que declaran las del paquete.
        let mut cargados: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for (unidad, binario) in systemd::activas_con_binario().map_err(Fallo::Otro)? {
            cargados.entry(unidad).or_default().push(binario);
        }
        let nombres: BTreeSet<String> = [&dejar.unidades, &ir.unidades, &cargados]
            .into_iter()
            .flat_map(|m| m.keys().cloned())
            .collect();
        let nombres: Vec<String> = nombres.into_iter().collect();
        let fichas = systemd::fichas(&nombres).map_err(Fallo::Otro)?;
        let unidades = nombres
            .into_iter()
            .map(|nombre| {
                let ficha = fichas.get(&nombre).cloned().unwrap_or_default();
                let rol = rol(
                    &ficha,
                    dejar.unidades.contains_key(&nombre),
                    ir.unidades.contains_key(&nombre),
                );
                let mut binarios = cargados.remove(&nombre).unwrap_or_default();
                // Una instalada a mano con el nombre de una del paquete solo depende de lo que ella arranca.
                if rol != Rol::Ajena {
                    for d in [dejar, ir] {
                        binarios.extend(d.unidades.get(&nombre).into_iter().flatten().cloned());
                    }
                }
                let otra_definicion =
                    rol != Rol::Ajena && dejar.unidad(&nombre) != ir.unidad(&nombre);
                Previa {
                    nombre,
                    rol,
                    corria: ficha.corre(),
                    habilitada: ficha.fichero == "enabled",
                    cambia: otra_definicion || binarios.iter().any(otro_binario),
                    invocacion: ficha.invocacion,
                }
            })
            .collect();
        Ok(Marca {
            cambio,
            limpieza: false,
            version,
            habia_dir,
            enlaces,
            sobrantes: ir.sobrantes(dejar),
            unidades,
        })
    }

    fn con_rol(&self, rol: Rol) -> Vec<String> {
        self.unidades
            .iter()
            .filter(|p| p.rol == rol)
            .map(|p| p.nombre.clone())
            .collect()
    }

    /// Lo que se hizo con las unidades, para el mensaje final.
    fn resumen(&self, arrancadas: &[String]) -> String {
        let nuevas = self.con_rol(Rol::Nueva);
        let reiniciadas: Vec<String> = arrancadas
            .iter()
            .filter(|u| !nuevas.contains(u))
            .cloned()
            .collect();
        format!(
            "nuevas: {}; reiniciadas: {}; quitadas: {}",
            lista(&nuevas),
            lista(&reiniciadas),
            lista(&self.con_rol(Rol::Retirada))
        )
    }

    fn texto(&self) -> String {
        let enlace = |e: &Option<(PathBuf, Version)>| {
            e.as_ref()
                .map_or(String::new(), |(d, _)| d.display().to_string())
        };
        let mut t = format!(
            "{FORMATO}\ncambio {}\nlimpieza {}\nversion {}\nhabia_dir {}\nactual {}\nanterior {}\n",
            match self.cambio {
                Cambio::Instalar => "instalar",
                Cambio::Volver => "volver",
            },
            self.limpieza,
            self.version,
            self.habia_dir,
            enlace(&self.enlaces.actual),
            enlace(&self.enlaces.anterior)
        );
        for s in &self.sobrantes {
            t.push_str(&format!("sobrante {s}\n"));
        }
        for p in &self.unidades {
            t.push_str(&format!(
                "unidad {} {} {} {} {} {}\n",
                p.nombre,
                match p.rol {
                    Rol::Nueva => "nueva",
                    Rol::Retirada => "retirada",
                    Rol::Comun => "comun",
                    Rol::Ajena => "ajena",
                    Rol::Enmascarada => "enmascarada",
                },
                p.corria,
                p.habilitada,
                p.cambia,
                p.invocacion
            ));
        }
        t
    }

    /// `None` si el texto no es una marca de este formato.
    fn analizar(texto: &str) -> Option<Marca> {
        let mut lineas = texto.lines();
        if lineas.next()? != FORMATO {
            return None;
        }
        let mut campo = |clave: &str| {
            let (k, v) = lineas.next()?.split_once(' ')?;
            (k == clave).then_some(v)
        };
        let enlace = |v: &str| match v {
            "" => Some(None),
            v => version_del_destino(Path::new(BASE), Path::new(v))
                .map(|version| Some((PathBuf::from(v), version))),
        };
        let mut marca = Marca {
            cambio: match campo("cambio")? {
                "instalar" => Cambio::Instalar,
                "volver" => Cambio::Volver,
                _ => return None,
            },
            limpieza: campo("limpieza")?.parse().ok()?,
            version: Version::analizar(campo("version")?)?,
            habia_dir: campo("habia_dir")?.parse().ok()?,
            enlaces: Enlaces {
                actual: enlace(campo("actual")?)?,
                anterior: enlace(campo("anterior")?)?,
            },
            sobrantes: Vec::new(),
            unidades: Vec::new(),
        };
        for linea in lineas {
            let (clave, valor) = linea.split_once(' ')?;
            match clave {
                "sobrante" => marca.sobrantes.push(valor.to_string()),
                "unidad" => {
                    let c: Vec<&str> = valor.split(' ').collect();
                    let [nombre, rol, corria, habilitada, cambia, invocacion] = c[..] else {
                        return None;
                    };
                    marca.unidades.push(Previa {
                        nombre: nombre.to_string(),
                        rol: match rol {
                            "nueva" => Rol::Nueva,
                            "retirada" => Rol::Retirada,
                            "comun" => Rol::Comun,
                            "ajena" => Rol::Ajena,
                            "enmascarada" => Rol::Enmascarada,
                            _ => return None,
                        },
                        corria: corria.parse().ok()?,
                        habilitada: habilitada.parse().ok()?,
                        cambia: cambia.parse().ok()?,
                        invocacion: invocacion.to_string(),
                    });
                }
                _ => return None,
            }
        }
        Some(marca)
    }

    fn leer(base: &Path) -> Result<Option<Marca>, Fallo> {
        let ruta = base.join(MARCA);
        let texto = match fs::read_to_string(&ruta) {
            Ok(t) => t,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
            Err(e) => {
                return Err(Fallo::es(
                    &format!("no se pudo leer {}", ruta.display()),
                    &e,
                ));
            }
        };
        Marca::analizar(&texto).map(Some).ok_or_else(|| {
            Fallo::Otro(format!(
                "una orden anterior quedó a medias y su marca, {}, no se entiende. Repite aquella orden con el \
                 vanaheim-instalar que la empezó",
                ruta.display()
            ))
        })
    }

    /// La deja en disco antes de volver: temporal, fsync, `rename(2)` y fsync del directorio.
    fn escribir(&self, base: &Path) -> Result<(), Fallo> {
        let temporal = base.join(format!("{MARCA}-tmp"));
        (|| {
            let mut f = File::create(&temporal)?;
            f.write_all(self.texto().as_bytes())?;
            f.sync_all()?;
            fs::rename(&temporal, base.join(MARCA))
        })()
        .map_err(|e| {
            let _ = fs::remove_file(&temporal);
            Fallo::es(&format!("no se pudo escribir {BASE}/{MARCA}"), &e)
        })?;
        sincronizar(base)
    }
}

/// Qué hacer con una unidad, según cómo está y qué versiones la traen.
fn rol(ficha: &Ficha, en_dejar: bool, en_ir: bool) -> Rol {
    if ficha.enmascarada() {
        return Rol::Enmascarada;
    }
    if ficha.existe() && !unidades::es_nuestra(&ficha.fragmento) {
        return Rol::Ajena;
    }
    match (en_dejar, en_ir) {
        (true, true) => Rol::Comun,
        (false, true) => Rol::Nueva,
        // Sin definición instalada (alguien la borró) no hay nada que parar ni que deshabilitar.
        (true, false) if ficha.existe() => Rol::Retirada,
        _ => Rol::Ajena,
    }
}

/// Coloca la versión extraída. Su directorio puede existir ya: es el de `anterior` tras un --volver, o un resto. Se
/// aparta intacto y se repone si la versión nueva no queda sana.
fn colocar(base: &Path, marca: &Marca, nuevo: &Path) -> Result<(), Fallo> {
    let dir = base.join(marca.version.to_string());
    if marca.habia_dir {
        fs::rename(&dir, respaldo(base, &marca.version))
            .map_err(|e| Fallo::es(&format!("no se pudo apartar {}", dir.display()), &e))?;
    }
    fs::rename(nuevo, &dir)
        .map_err(|e| Fallo::es(&format!("no se pudo colocar {}", dir.display()), &e))?;
    sincronizar(base)
}

/// Donde se aparta el directorio que ya había de una versión.
fn respaldo(base: &Path, version: &Version) -> PathBuf {
    base.join(format!(".respaldo-{version}"))
}

/// Pasa `actual` a la versión de la orden y `anterior` a la que era actual.
fn enlazar(base: &Path, marca: &Marca) -> Result<(), Fallo> {
    if let Some((destino, _)) = &marca.enlaces.actual {
        poner_enlace(base, "anterior", destino)?;
    }
    let destino = match (&marca.cambio, &marca.enlaces.anterior) {
        (Cambio::Volver, Some((destino, _))) => destino.clone(),
        _ => PathBuf::from(marca.version.to_string()),
    };
    poner_enlace(base, "actual", &destino)?;
    sincronizar(base)
}

/// Quita las unidades que ya no vienen, instala las definiciones de la versión nueva y habilita las unidades nuevas.
/// Devuelve las que hay que arrancar o reiniciar.
fn cambiar_unidades(
    marca: &Marca,
    dejar: &Definiciones,
    ir: &Definiciones,
) -> Result<Vec<String>, Fallo> {
    let mut arrancar = marca.con_rol(Rol::Nueva);
    if dejar.hay() || ir.hay() {
        systemd::retirar(&marca.con_rol(Rol::Retirada)).map_err(Fallo::Otro)?;
        ir.poner(&dejar.sobrantes(ir))?;
        systemd::habilitar(&arrancar).map_err(Fallo::Otro)?;
        systemd::recargar().map_err(Fallo::Otro)?;
        systemd::olvidar_fallos(&marca.con_rol(Rol::Retirada));
        if marca.cambio == Cambio::Volver && ir.tmpfiles() != dejar.tmpfiles() {
            unidades::reponer_directorios(ir);
        }
    }
    arrancar.extend(
        marca
            .unidades
            .iter()
            .filter(|p| matches!(p.rol, Rol::Comun | Rol::Ajena) && p.corria && p.cambia)
            .map(|p| p.nombre.clone()),
    );
    Ok(arrancar)
}

/// Arranca o reinicia las unidades y espera a que queden sanas. Con `hasta_vanaheimd`, si otra falla se espera también a
/// saber de [`salud::VANAHEIMD`].
fn arrancar(unidades: &[String], hasta_vanaheimd: bool) -> Result<(), Insanas> {
    avisar_salud(unidades);
    let Err(causa) = systemd::reiniciar(unidades) else {
        return salud::vigilar(unidades, hasta_vanaheimd);
    };
    let suyo: Vec<String> = unidades
        .iter()
        .filter(|u| hasta_vanaheimd && *u == salud::VANAHEIMD)
        .cloned()
        .collect();
    Err(match salud::vigilar(&suyo, false) {
        Ok(()) => Insanas {
            causa,
            vanaheimd: false,
        },
        Err(i) => Insanas {
            causa: format!("{causa}; {}", i.causa),
            vanaheimd: i.vanaheimd,
        },
    })
}

/// Resultado de deshacer una orden.
#[derive(Default)]
struct Deshecho {
    /// Unidades que se arrancaron o reiniciaron con la versión de antes.
    reiniciadas: Vec<String>,
    /// Lo que no se pudo reponer. Si hay algo, la marca se queda para que la orden siguiente lo intente otra vez.
    notas: Vec<String>,
}

/// Cuándo se deshace una orden.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Momento {
    /// En la propia orden, porque algo falló.
    EnLaOrden,
    /// En la siguiente, porque se cortó. Entre las dos, Jeremi pudo parar servicios.
    TrasUnCorte,
}

/// Deja todo como dice la marca que estaba antes de la orden. Sirve para la vuelta atrás y para recoger una orden
/// cortada en cualquier punto, también si se corta aquí mismo: repetirla no cambia el resultado.
fn deshacer(base: &Path, marca: &Marca, momento: Momento) -> Deshecho {
    let mut res = Deshecho::default();
    let dejar = match Definiciones::de_version(dir_de(base, &marca.enlaces.actual).as_deref()) {
        Ok(d) => d,
        Err(f) => {
            res.notas.push(f.to_string());
            return res;
        }
    };
    let ir =
        Definiciones::de_version(Some(&base.join(marca.version.to_string()))).unwrap_or_default();
    let notas = &mut res.notas;
    let mut anotar = |r: Result<(), String>| {
        if let Err(e) = r {
            notas.push(e);
        }
    };

    // Las nuevas se paran mientras todavía tienen su definición.
    let nuevas = marca.con_rol(Rol::Nueva);
    let puestas = systemd::fichas(&nuevas).and_then(|fichas| {
        let puestas: Vec<String> = nuevas
            .iter()
            .filter(|u| {
                fichas
                    .get(*u)
                    .is_some_and(|f| unidades::es_nuestra(&f.fragmento))
            })
            .cloned()
            .collect();
        systemd::retirar(&puestas)
    });
    anotar(puestas);
    anotar(restaurar_enlaces(base, &marca.enlaces).map_err(|f| f.to_string()));
    if marca.cambio == Cambio::Instalar {
        anotar(deshacer_directorio(base, marca).map_err(|f| f.to_string()));
    }

    let retiradas = marca.con_rol(Rol::Retirada);
    if dejar.hay() || !marca.sobrantes.is_empty() {
        anotar(dejar.poner(&marca.sobrantes).map_err(|f| f.to_string()));
        // Una que Jeremi enmascaró después del corte no se puede habilitar, y se respeta.
        let habilitar = systemd::fichas(&retiradas).and_then(|fichas| {
            let habilitar: Vec<String> = marca
                .unidades
                .iter()
                .filter(|p| p.rol == Rol::Retirada && p.habilitada)
                .filter(|p| !fichas.get(&p.nombre).is_some_and(Ficha::enmascarada))
                .map(|p| p.nombre.clone())
                .collect();
            systemd::habilitar(&habilitar)
        });
        anotar(habilitar);
        anotar(systemd::recargar());
        systemd::olvidar_fallos(&nuevas);
        if dejar.hay() && dejar.tmpfiles() != ir.tmpfiles() {
            unidades::reponer_directorios(&dejar);
        }
    }

    // Se rearranca lo que cambia entre las dos versiones y corre desde después de empezar la orden; lo que sigue en la
    // misma invocación no llegó a tocarse. Y lo que corría y ya no corre: también lo que no cambia, porque parar una
    // unidad para las que la requieren. Salvo tras un corte: si lo que no cambia está parado, lo normal es que fuera
    // Jeremi.
    let nombres: Vec<String> = marca.unidades.iter().map(|p| p.nombre.clone()).collect();
    match systemd::fichas(&nombres) {
        Ok(fichas) => {
            for p in &marca.unidades {
                let f = fichas.get(&p.nombre).cloned().unwrap_or_default();
                if p.rol == Rol::Nueva || f.enmascarada() || !f.existe() {
                    continue;
                }
                let rearrancar = if f.corre() {
                    p.cambia && f.invocacion != p.invocacion
                } else {
                    p.corria && (p.cambia || momento == Momento::EnLaOrden)
                };
                if rearrancar {
                    res.reiniciadas.push(p.nombre.clone());
                }
            }
        }
        Err(e) => anotar(Err(e)),
    }
    res
}

/// Deshace una orden que falló y devuelve el error que hay que dar.
fn revertir(base: &Path, marca: &Marca, causa: Fallo) -> Fallo {
    let Deshecho {
        reiniciadas,
        mut notas,
    } = deshacer(base, marca, Momento::EnLaOrden);
    // La marca se quita con los servicios ya rearrancados: un corte antes los dejaría parados, o con la versión que
    // falló, sin que ninguna orden posterior se enterase.
    let rearranque = systemd::reiniciar(&reiniciadas);
    if notas.is_empty()
        && let Err(f) = limpiar_temporales(base).and_then(|()| quitar_marca(base))
    {
        notas.push(f.to_string());
    }
    if !notas.is_empty() {
        notas.push("la vuelta atrás no terminó: repite la orden para completarla".into());
    }
    if let Err(e) = rearranque {
        notas.push(format!("no se pudieron reiniciar con esa versión: {e}"));
    } else if let Err(e) = salud::vigilar(&reiniciadas, false) {
        notas.push(format!("con esa versión tampoco quedan sanas: {}", e.causa));
    }
    let con_notas = |mut mensaje: String| {
        for n in &notas {
            mensaje.push_str("; ");
            mensaje.push_str(n);
        }
        mensaje
    };
    match causa {
        Fallo::Salud(causa) => {
            let sigue = nombre_de(&marca.enlaces.actual);
            let v = &marca.version;
            Fallo::Salud(con_notas(match marca.cambio {
                Cambio::Instalar => format!(
                    "la versión {v} no pasó la comprobación de salud ({causa}); se volvió a la versión {sigue}"
                ),
                Cambio::Volver => format!(
                    "no se volvió a la versión {v}: no pasó la comprobación de salud ({causa}); sigue la versión {sigue}"
                ),
            }))
        }
        otro => Fallo::Otro(con_notas(otro.to_string())),
    }
}

/// Termina una orden anterior que quedó a medias: la deshace, o solo limpia si ya había acabado. Devuelve las
/// unidades que rearrancó, sin esperar a que queden sanas.
fn cerrar(base: &Path, marca: &Marca) -> Result<Vec<String>, Fallo> {
    if marca.limpieza {
        limpieza(base)?;
        return Ok(Vec::new());
    }
    println!(
        "vanaheim-instalar: la orden anterior (a la versión {}) quedó a medias; se deshace antes de seguir (versión previa: {})",
        marca.version,
        nombre_de(&marca.enlaces.actual)
    );
    // El corte pudo llegar entre escribir una definición y recargar.
    systemd::recargar().map_err(Fallo::Otro)?;
    let d = deshacer(base, marca, Momento::TrasUnCorte);
    if !d.notas.is_empty() {
        return Err(Fallo::Otro(format!(
            "la orden anterior quedó a medias y no se pudo deshacer: {}",
            d.notas.join("; ")
        )));
    }
    if let Err(e) = systemd::reiniciar(&d.reiniciadas) {
        // No bloquea la orden nueva, que puede ser justo la que lo arregla.
        eprintln!("vanaheim-instalar: aviso: {e}");
    }
    limpiar_temporales(base)?;
    quitar_marca(base)?;
    Ok(d.reiniciadas)
}

/// Borra lo que sobra al terminar una instalación (quedan la versión actual y la anterior) y, al final, la marca.
fn limpieza(base: &Path) -> Result<(), Fallo> {
    limpiar_temporales(base)?;
    let enlaces = leer_enlaces(base)?;
    let conservar: Vec<String> = [&enlaces.actual, &enlaces.anterior]
        .into_iter()
        .flatten()
        .map(|(_, v)| v.to_string())
        .collect();
    retener(base, &conservar);
    quitar_marca(base)
}

/// Quita la marca y lo deja en disco: si reapareciera tras un corte de luz, la orden siguiente desharía una que terminó.
fn quitar_marca(base: &Path) -> Result<(), Fallo> {
    quitar(&base.join(MARCA))?;
    sincronizar(base)
}

/// Salud de lo que se rearrancó al recoger una orden a medias.
fn vigilar_recuperadas(unidades: &[String], version: &Version) -> Result<(), Fallo> {
    avisar_salud(unidades);
    salud::vigilar(unidades, false).map_err(|i| {
        Fallo::Salud(format!(
            "se recogió la orden anterior, que quedó a medias, pero la versión {version} no pasó la comprobación de \
             salud: {}",
            i.causa
        ))
    })
}

/// Directorio de la versión de un enlace.
fn dir_de(base: &Path, enlace: &Option<(PathBuf, Version)>) -> Option<PathBuf> {
    enlace.as_ref().map(|(_, v)| base.join(v.to_string()))
}

/// Versión de un enlace, para los mensajes.
fn nombre_de(enlace: &Option<(PathBuf, Version)>) -> String {
    enlace
        .as_ref()
        .map_or("ninguna".to_string(), |(_, v)| v.to_string())
}

/// Desde aquí SIGINT, SIGTERM y SIGHUP ya no terminan el proceso: la orden sigue hasta dejar los enlaces y los
/// servicios en un estado coherente (instalada y sana, o vuelta atrás). De un corte de luz se encarga la marca.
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
fn deshacer_directorio(base: &Path, marca: &Marca) -> Result<(), Fallo> {
    let dir = base.join(marca.version.to_string());
    let respaldo = respaldo(base, &marca.version);
    let apartado = existe(&respaldo)?;
    if marca.habia_dir && !apartado {
        // Todavía no se había apartado, o ya se repuso: el que está es el de antes.
        return Ok(());
    }
    if existe(&dir)? {
        let fallida = base.join(format!(".fallida-{}", marca.version));
        borrar_dir(&fallida);
        fs::rename(&dir, &fallida)
            .map_err(|e| Fallo::es(&format!("no se pudo apartar {}", dir.display()), &e))?;
        borrar_dir(&fallida);
    }
    if apartado {
        fs::rename(&respaldo, &dir)
            .map_err(|e| Fallo::es(&format!("no se pudo reponer {}", dir.display()), &e))?;
    }
    sincronizar(base)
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
            ".en-curso-",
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

#[cfg(test)]
mod pruebas {
    use super::{Cambio, Enlaces, Marca, Previa, Rol, rol};
    use crate::systemd::Ficha;
    use crate::version::Version;
    use std::path::PathBuf;

    fn v(texto: &str) -> Version {
        Version::analizar(texto).expect("versión válida")
    }

    #[test]
    fn la_marca_se_lee_como_se_escribe() {
        let previa = |nombre: &str, rol, invocacion: &str| Previa {
            nombre: nombre.into(),
            rol,
            corria: rol != Rol::Nueva,
            habilitada: rol == Rol::Retirada,
            invocacion: invocacion.into(),
            cambia: rol == Rol::Comun,
        };
        let mut marca = Marca {
            cambio: Cambio::Instalar,
            limpieza: false,
            version: v("1.2.0"),
            habia_dir: true,
            enlaces: Enlaces {
                actual: Some((PathBuf::from("/opt/vanaheim/1.1.0"), v("1.1.0"))),
                anterior: Some((PathBuf::from("1.0.0"), v("1.0.0"))),
            },
            sobrantes: vec!["systemd/system/urd.service".into()],
            unidades: vec![
                previa("urd.service", Rol::Nueva, ""),
                previa("a.service", Rol::Retirada, "0af1"),
                previa("b.service", Rol::Comun, "0af2"),
                previa("c.service", Rol::Ajena, "0af3"),
                previa("d.service", Rol::Enmascarada, ""),
            ],
        };
        assert_eq!(Marca::analizar(&marca.texto()), Some(marca.clone()));
        marca.cambio = Cambio::Volver;
        marca.limpieza = true;
        marca.enlaces = Enlaces {
            actual: None,
            anterior: None,
        };
        marca.sobrantes.clear();
        marca.unidades.clear();
        assert_eq!(Marca::analizar(&marca.texto()), Some(marca.clone()));

        let texto = marca.texto();
        for malo in [
            String::new(),
            texto.replace("formato 1", "formato 2"),
            texto.replace("version 1.2.0", "version ../../etc"),
            texto.replace("actual ", "actual /etc/1.0.0"),
            format!("{texto}otra cosa\n"),
        ] {
            assert_eq!(Marca::analizar(&malo), None, "{malo}");
        }
    }

    #[test]
    fn que_se_hace_con_cada_unidad() {
        let ficha = |carga: &str, fragmento: &str| Ficha {
            carga: carga.into(),
            fragmento: fragmento.into(),
            ..Ficha::default()
        };
        let nuestra = ficha("loaded", "/usr/local/lib/systemd/system/u.service");
        let a_mano = ficha("loaded", "/etc/systemd/system/u.service");
        let tapada = ficha("masked", "/etc/systemd/system/u.service");
        let no_esta = ficha("not-found", "");
        for (f, en_dejar, en_ir, esperado) in [
            (&nuestra, true, true, Rol::Comun),
            (&nuestra, true, false, Rol::Retirada),
            (&no_esta, false, true, Rol::Nueva),
            (&no_esta, true, false, Rol::Ajena),
            (&a_mano, false, true, Rol::Ajena),
            (&a_mano, true, false, Rol::Ajena),
            (&a_mano, false, false, Rol::Ajena),
            (&tapada, false, true, Rol::Enmascarada),
            (&tapada, true, true, Rol::Enmascarada),
        ] {
            assert_eq!(rol(f, en_dejar, en_ir), esperado, "{f:?}");
        }
    }
}
