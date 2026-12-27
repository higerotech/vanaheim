//! Limpieza de los textos del resumen: acaban en una terminal y los escribe otro sistema.

use crate::configuracion::Token;

/// En caracteres Unicode, después de limpiar.
const LARGO_MAXIMO: usize = 300;
/// Lo que se enseña en lugar del token.
const OCULTO: &str = "[oculto]";

/// Quita los caracteres de control, los invisibles y los que cambian la dirección del texto; oculta el token si viene
/// dentro; y corta a 300 caracteres. En ese orden: al revés, limpiar o cortar podría dejar el token a la vista.
pub fn limpiar(texto: &str, token: &Token) -> String {
    let visibles: Vec<char> = texto
        .chars()
        .filter_map(|c| {
            if es_salto(c) {
                Some(' ')
            } else {
                (!c.is_control() && !es_invisible(c)).then_some(c)
            }
        })
        .collect();
    ocultar(&visibles, token)
        .chars()
        .take(LARGO_MAXIMO)
        .collect()
}

/// Separan palabras: pasan a espacio.
const fn es_salto(c: char) -> bool {
    matches!(c, '\t'..='\r' | '\u{85}' | '\u{2028}' | '\u{2029}')
}

/// No se ven, o invierten el texto que los sigue (CP-2.1 de T-010).
const fn es_invisible(c: char) -> bool {
    matches!(c,
        '\u{AD}' | '\u{34F}' | '\u{61C}' | '\u{115F}' | '\u{1160}' | '\u{180B}'..='\u{180F}'
        | '\u{200B}'..='\u{200F}' | '\u{2028}'..='\u{202E}' | '\u{2060}'..='\u{206F}' | '\u{3164}'
        | '\u{FE00}'..='\u{FE0F}' | '\u{FEFF}' | '\u{FFA0}' | '\u{FFF9}'..='\u{FFFB}'
        | '\u{E0000}'..='\u{E0FFF}')
}

/// Cambia cada aparición del token, también partido por espacios: un salto de línea en medio lo dejaría así.
fn ocultar(visibles: &[char], token: &Token) -> String {
    let buscado: Vec<char> = token.valor().chars().collect();
    let solidos: Vec<usize> = (0..visibles.len())
        .filter(|&i| visibles[i] != ' ')
        .collect();
    let mut salida = String::with_capacity(visibles.len());
    let (mut copiado, mut i) = (0, 0);
    while let Some(tramo) = solidos.get(i..i + buscado.len()) {
        if tramo.iter().zip(&buscado).all(|(&p, b)| visibles[p] == *b) {
            salida.extend(&visibles[copiado..tramo[0]]);
            salida.push_str(OCULTO);
            copiado = tramo[tramo.len() - 1] + 1;
            i += buscado.len();
        } else {
            i += 1;
        }
    }
    salida.extend(&visibles[copiado..]);
    salida
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const T: &str = "0123456789abcdefghijABCDEFGHIJ-_";

    fn limpio(texto: &str) -> String {
        limpiar(texto, &Token::de_prueba(T))
    }

    #[test]
    fn quita_lo_que_no_se_ve_y_conserva_el_resto() {
        assert_eq!(
            limpio("\u{1b}[2Ja\u{202e}b\u{200b}c\nñ € 🌳"),
            "[2Jabc ñ € 🌳"
        );
        assert_eq!(limpio(&"ñ".repeat(301)).chars().count(), 300);
    }

    #[test]
    fn oculta_el_token_aunque_llegue_partido() {
        assert_eq!(
            limpio(&format!("a {T} b{T}{T}")),
            "a [oculto] b[oculto][oculto]"
        );
        for medio in ["\0", "\u{200b}", "\n", "\u{2028}", " \t "] {
            let partido = format!("<{}{medio}{}>", &T[..12], &T[12..]);
            assert_eq!(limpio(&partido), "<[oculto]>", "{medio:?}");
        }
        // Cortado a 300 después de ocultar: no asoma el principio del token.
        let largo = limpio(&("x".repeat(290) + T));
        assert_eq!(largo, "x".repeat(290) + "[oculto]");
    }
}
