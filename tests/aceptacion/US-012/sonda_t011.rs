//! Sonda de T-011 (HIG-284): llama a `dominio::sondeo` con lo que le dicta la prueba y enseña lo que responde.
//!
//! La compila `apoyo_t011.py` en Docker, como crate temporal fuera del workspace. No contiene ningún oráculo.
//!
//! Órdenes, una por línea en la entrada estándar (los instantes, en nanosegundos):
//!   N                       Histeresis::nueva; enseña el estado y el último contacto
//!   A <ahora> <1|0>         anotar un sondeo bueno (1) o fallido (0); enseña lo mismo
//!   M <ahora> <veces>       anotar tantos fallos seguidos con el mismo instante; enseña lo mismo una vez

use dominio::sondeo::{Estado, Histeresis};
use std::fmt::Debug;
use std::io::BufRead;
use std::time::Duration;

fn derivados<T: Debug + Clone + Copy + PartialEq + Eq>(valor: T) -> T {
    valor
}

fn nombre(valor: Estado) -> &'static str {
    match valor {
        Estado::Desconocido => "desconocido",
        Estado::Arriba => "arriba",
        Estado::Caido => "caido",
    }
}

fn instante(texto: &str) -> Duration {
    Duration::from_nanos(texto.parse().expect("instante"))
}

fn ensenar(h: &Histeresis) {
    let ultimo: Option<Duration> = h.ultimo_contacto();
    println!(
        "{} {}",
        nombre(h.estado()),
        ultimo.map_or("-".to_string(), |u| u.as_nanos().to_string())
    );
}

fn main() {
    derivados(Estado::Desconocido);
    let mut h: Histeresis = Histeresis::nueva();
    for linea in std::io::stdin().lock().lines() {
        let linea = linea.expect("entrada");
        let p: Vec<&str> = linea.split(' ').collect();
        match p[0] {
            "N" => h = Histeresis::nueva(),
            "A" => h.anotar(instante(p[1]), p[2] == "1"),
            "M" => {
                for _ in 0..p[2].parse::<u32>().expect("veces") {
                    h.anotar(instante(p[1]), false);
                }
            }
            otra => panic!("orden que la sonda no conoce: {otra}"),
        }
        ensenar(&h);
    }
}
