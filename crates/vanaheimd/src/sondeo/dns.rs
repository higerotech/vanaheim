//! Una consulta DNS mínima: tipo A, por UDP y sin caché. No sirve el resolutor del sistema, que preguntaría a otros
//! servidores.

use std::io::ErrorKind;
use std::net::{Ipv4Addr, UdpSocket};
use std::time::Instant;

use super::{al_azar, queda};

const CABECERA: usize = 12;
/// Tipo A y clase IN.
const A_IN: [u8; 4] = [0, 1, 0, 1];

/// `Some` si `servidor` da una dirección para `nombre` antes de `limite`.
pub fn responde(servidor: Ipv4Addr, nombre: &str, limite: Instant) -> Option<()> {
    let socket = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0)).ok()?;
    // Conectado, el núcleo descarta lo que venga de otra dirección o de otro puerto.
    socket.connect((servidor, 53)).ok()?;
    let consulta = consulta(al_azar().to_be_bytes(), nombre);
    socket.send(&consulta).ok()?;
    let mut datos = [0; 4096];
    loop {
        socket.set_read_timeout(Some(queda(limite)?)).ok()?;
        match socket.recv(&mut datos) {
            Ok(n) => {
                if es_para(&consulta, &datos[..n]) {
                    return trae_direccion(&datos[..n], consulta.len());
                }
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(_) => return None,
        }
    }
}

/// `nombre` ya está comprobado: etiquetas de 1 a 63 bytes.
fn consulta(azar: [u8; 8], nombre: &str) -> Vec<u8> {
    // Identificador, consulta estándar con recursión, y una sola pregunta.
    let mut c = vec![azar[0], azar[1], 1, 0, 0, 1, 0, 0, 0, 0, 0, 0];
    for etiqueta in nombre.split('.') {
        c.push(etiqueta.len() as u8);
        c.extend(etiqueta.as_bytes());
    }
    c.push(0);
    c.extend(A_IN);
    c
}

/// Si es una respuesta, con el mismo identificador y la misma pregunta. El nombre puede cambiar de mayúsculas.
fn es_para(consulta: &[u8], r: &[u8]) -> bool {
    r.len() >= consulta.len()
        && r[..2] == consulta[..2]
        && r[2] & 0x80 != 0
        && r[4..6] == [0, 1]
        && r[CABECERA..consulta.len()].eq_ignore_ascii_case(&consulta[CABECERA..])
}

/// `Some` si la respuesta está entera, no dice error y tiene al menos una dirección. `inicio` es donde acaba la pregunta.
fn trae_direccion(r: &[u8], inicio: usize) -> Option<()> {
    let entero = |i: usize| {
        Some(usize::from(u16::from_be_bytes([
            *r.get(i)?,
            *r.get(i + 1)?,
        ])))
    };
    // Operación distinta de consulta, respuesta cortada o código de error.
    if r[2] & 0x7A != 0 || r[3] & 0x0F != 0 {
        return None;
    }
    let respuestas = entero(6)?;
    let registros = respuestas + entero(8)? + entero(10)?;
    let mut hay = false;
    let mut i = inicio;
    for n in 0..registros {
        i = fin_del_nombre(r, i)?;
        let largo = entero(i + 8)?;
        let datos = i + 10;
        hay |= n < respuestas && r[i..i + 4] == A_IN && largo == 4;
        i = datos + largo;
        if i > r.len() {
            return None;
        }
    }
    hay.then_some(())
}

/// Dónde acaba el nombre que empieza en `inicio`. Lo recorre entero, también por sus punteros, que solo pueden ir hacia
/// atrás: así no hay bucles.
fn fin_del_nombre(r: &[u8], inicio: usize) -> Option<usize> {
    let mut fin = None;
    let (mut i, mut tope) = (inicio, inicio);
    loop {
        let largo = usize::from(*r.get(i)?);
        match largo {
            0 => return fin.or(Some(i + 1)),
            1..=63 => i += 1 + largo,
            192.. => {
                let destino = (largo & 0x3F) << 8 | usize::from(*r.get(i + 1)?);
                fin = fin.or(Some(i + 2));
                if !(CABECERA..tope).contains(&destino) {
                    return None;
                }
                (i, tope) = (destino, destino);
            }
            _ => return None,
        }
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    /// Respuesta a `c` con estos registros en la sección de respuestas.
    fn respuesta(c: &[u8], registros: &[&[u8]]) -> Vec<u8> {
        let mut r = c.to_vec();
        r[2] |= 0x80;
        r[7] = registros.len() as u8;
        r.extend(registros.concat());
        r
    }

    #[test]
    fn solo_vale_una_direccion_en_una_respuesta_entera() {
        let c = consulta([7; 8], "Pi.casa.example");
        let a = [0xC0, 12, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4, 192, 0, 2, 1];
        let cname = [0xC0, 12, 0, 5, 0, 1, 0, 0, 0, 60, 0, 2, 0xC0, 15];
        let vale = |r: &[u8]| es_para(&c, r) && trae_direccion(r, c.len()).is_some();
        let buena = respuesta(&c, &[&cname, &a]);
        assert!(vale(&buena));
        assert!(!vale(&respuesta(&c, &[&cname])) && !vale(&respuesta(&c, &[])));
        // Cortada en cualquier byte, tampoco vale.
        assert!((0..buena.len()).all(|n| !vale(&buena[..n])));
        // Otro identificador, consulta en vez de respuesta, cortada, NXDOMAIN, más registros de los que trae.
        for (i, x) in [(0, 8), (2, 1), (2, 0x83), (3, 3), (7, 3), (11, 1)] {
            let mut mala = buena.clone();
            mala[i] = x;
            assert!(!vale(&mala), "byte {i} = {x}");
        }
        // Un puntero a sí mismo.
        let mut bucle = a;
        bucle[1] = c.len() as u8;
        assert!(!vale(&respuesta(&c, &[&bucle])));
    }
}
