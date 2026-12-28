//! Sonda de T-010 (HIG-283): llama a `dominio::estado` con lo que le dicta la prueba y enseña lo que responde.
//!
//! La compila `apoyo_t010.py` en Docker, como crate temporal fuera del workspace. No contiene ningún oráculo.
//!
//! Órdenes, una por línea en la entrada estándar (los instantes, en nanosegundos):
//!   T <texto en hexadecimal>            EstadoGlobal::desde_texto y como_texto
//!   N                                   Seguimiento::nuevo
//!   R <ahora> <generado|-> <estado|->   recibir
//!   F <fallo>                           fallar
//!   C <ahora>                           cabecera

use dominio::estado::{Cabecera, EstadoGlobal, Fallo, Seguimiento};
use std::fmt::Debug;
use std::io::BufRead;
use std::time::Duration;

fn derivados<T: Debug + Clone + Copy + PartialEq + Eq>(valor: T) -> T {
    valor
}

fn estado(texto: &str) -> Option<EstadoGlobal> {
    match texto {
        "NORMAL" => Some(EstadoGlobal::Normal),
        "DEGRADADA" => Some(EstadoGlobal::Degradada),
        "CRITICA" => Some(EstadoGlobal::Critica),
        "SIN_DATOS" => Some(EstadoGlobal::SinDatos),
        "-" => None,
        otro => panic!("estado que la sonda no conoce: {otro}"),
    }
}

fn nombre_estado(valor: Option<EstadoGlobal>) -> &'static str {
    match valor {
        Some(EstadoGlobal::Normal) => "NORMAL",
        Some(EstadoGlobal::Degradada) => "DEGRADADA",
        Some(EstadoGlobal::Critica) => "CRITICA",
        Some(EstadoGlobal::SinDatos) => "SIN_DATOS",
        None => "-",
    }
}

fn fallo(texto: &str) -> Fallo {
    match texto {
        "sin_configurar" => Fallo::SinConfigurar,
        "token_invalido" => Fallo::TokenInvalido,
        "sin_autorizacion" => Fallo::SinAutorizacion,
        "sin_respuesta" => Fallo::SinRespuesta,
        "http" => Fallo::Http,
        "ilegible" => Fallo::Ilegible,
        otro => panic!("fallo que la sonda no conoce: {otro}"),
    }
}

fn nombre_fallo(valor: Option<Fallo>) -> &'static str {
    match valor {
        Some(Fallo::SinConfigurar) => "sin_configurar",
        Some(Fallo::TokenInvalido) => "token_invalido",
        Some(Fallo::SinAutorizacion) => "sin_autorizacion",
        Some(Fallo::SinRespuesta) => "sin_respuesta",
        Some(Fallo::Http) => "http",
        Some(Fallo::Ilegible) => "ilegible",
        None => "-",
    }
}

fn instante(texto: &str) -> Duration {
    Duration::from_nanos(texto.parse().expect("instante"))
}

fn main() {
    derivados(EstadoGlobal::Normal);
    derivados(Fallo::Http);
    let mut s: Seguimiento = Seguimiento::nuevo();
    for linea in std::io::stdin().lock().lines() {
        let linea = linea.expect("entrada");
        let p: Vec<&str> = linea.split(' ').collect();
        match p[0] {
            "T" => {
                let hexa = p.get(1).copied().unwrap_or("");
                let bytes: Vec<u8> = (0..hexa.len() / 2)
                    .map(|i| u8::from_str_radix(&hexa[2 * i..2 * i + 2], 16).expect("hexadecimal"))
                    .collect();
                let texto = String::from_utf8(bytes).expect("utf-8");
                match EstadoGlobal::desde_texto(&texto) {
                    Some(e) => {
                        let vuelta: &'static str = e.como_texto();
                        println!("{} {}", nombre_estado(Some(e)), vuelta);
                    }
                    None => println!("- -"),
                }
            }
            "N" => s = Seguimiento::nuevo(),
            "R" => {
                let generado: Option<u64> = match p[2] {
                    "-" => None,
                    n => Some(n.parse().expect("generado")),
                };
                s.recibir(instante(p[1]), generado, estado(p[3]));
            }
            "F" => s.fallar(fallo(p[1])),
            "C" => {
                let c: Cabecera = s.cabecera(instante(p[1]));
                let edad: Option<Duration> = c.edad;
                println!(
                    "{} {} {}",
                    nombre_estado(c.estado),
                    edad.map_or("-".to_string(), |e| e.as_nanos().to_string()),
                    nombre_fallo(c.fallo)
                );
            }
            otra => panic!("orden que la sonda no conoce: {otra}"),
        }
    }
}
