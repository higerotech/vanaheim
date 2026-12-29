//! Las horas de Gjallarhorn (RFC 3339), en segundos desde 1970. El reloj del Pi no interviene: solo se comparan entre ellas y
//! con la hora del resumen.

/// `None` si no se puede leer entera: una hora a medias daría una antigüedad falsa.
pub fn segundos(texto: &str) -> Option<f64> {
    let (fecha, resto) = texto.trim().split_once('T')?;
    let (hora, zona) = match resto.strip_suffix('Z') {
        Some(hora) => (hora, 0),
        None => {
            let (hora, zona) = resto.split_at(resto.rfind(['+', '-'])?);
            let (horas, minutos) = zona[1..].split_once(':')?;
            let zona_s = numero(horas, 2, 0, 23)? * 3600 + numero(minutos, 2, 0, 59)? * 60;
            (
                hora,
                if zona.starts_with('-') {
                    -zona_s
                } else {
                    zona_s
                },
            )
        }
    };
    let mut partes = fecha.split('-');
    let ano = numero(partes.next()?, 4, 1, 9999)?;
    let mes = numero(partes.next()?, 2, 1, 12)?;
    let ultimo = dias(ano + mes / 12, mes % 12 + 1, 1) - dias(ano, mes, 1);
    let dia = numero(partes.next()?, 2, 1, ultimo)?;
    let mut reloj = hora.split(':');
    let horas = numero(reloj.next()?, 2, 0, 23)?;
    let minutos = numero(reloj.next()?, 2, 0, 59)?;
    let (enteros, fraccion) = match reloj.next() {
        Some(s) => s.split_once('.').unwrap_or((s, "0")),
        None => ("00", "0"),
    };
    let segundos = numero(enteros, 2, 0, 60)?;
    let digitos = !fraccion.is_empty() && fraccion.bytes().all(|b| b.is_ascii_digit());
    if !digitos || partes.next().is_some() || reloj.next().is_some() {
        return None;
    }
    let fraccion: f64 = format!("0.{fraccion}").parse().ok()?;
    let total = dias(ano, mes, dia) * 86_400 + horas * 3600 + minutos * 60 + segundos - zona;
    Some(
        f64::from(i32::try_from(total / 86_400).ok()?) * 86_400.0
            + f64::from(i32::try_from(total % 86_400).ok()?)
            + fraccion,
    )
}

/// Exactamente esas cifras, y entre esos valores.
fn numero(texto: &str, cifras: usize, minimo: i64, maximo: i64) -> Option<i64> {
    let valido = texto.len() == cifras && texto.bytes().all(|b| b.is_ascii_digit());
    let valor = texto.parse().ok().filter(|_| valido)?;
    (minimo..=maximo).contains(&valor).then_some(valor)
}

/// Días desde el 1 de enero de 1970. El año empieza en marzo, para que el día de más de los bisiestos caiga al final.
const fn dias(ano: i64, mes: i64, dia: i64) -> i64 {
    let ano = if mes > 2 { ano } else { ano - 1 };
    let del_ano = (153 * ((mes + 9) % 12) + 2) / 5 + dia - 1;
    365 * ano + ano / 4 - ano / 100 + ano / 400 + del_ano - 719_468
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn la_misma_hora_de_varias_formas() {
        for texto in [
            "2026-12-06T19:25:00Z",
            "2026-12-06T19:25Z",
            "2026-12-06T19:25:00.000Z",
            "2026-12-06T15:25:00-04:00",
            "2026-12-07T00:55:00+05:30",
        ] {
            assert_eq!(segundos(texto), Some(1_796_585_100.0), "{texto}");
        }
        assert_eq!(segundos("1970-01-01T00:00:01.5Z"), Some(1.5));
        assert_eq!(segundos("1969-12-31T23:59:59Z"), Some(-1.0));
    }

    #[test]
    fn el_calendario() {
        let dia = |texto: &str| segundos(&format!("{texto}T00:00:00Z")).map(|s| s / 86_400.0);
        for (un_dia, el_siguiente) in [
            ("2028-02-28", "2028-02-29"),
            ("2028-02-29", "2028-03-01"),
            ("2027-02-28", "2027-03-01"),
            ("2100-02-28", "2100-03-01"),
            ("2026-12-31", "2027-01-01"),
        ] {
            assert_eq!(dia(un_dia).map(|d| d + 1.0), dia(el_siguiente), "{un_dia}");
            assert!(dia(un_dia).is_some());
        }
        assert_eq!(dia("2027-02-29"), None);
    }

    #[test]
    fn lo_que_no_es_una_hora() {
        for texto in [
            "",
            "T",
            "ayer",
            "2026-12-06",
            "2026-12-06T19:25:00",
            "2026-13-06T19:25:00Z",
            "2026-12-06T24:00:00Z",
            "2026-12-06T19:25:0éZ",
            "2026-12-06T19:25:00.Z",
            "2026-12-06T19:25:00:00Z",
            "2026-12-06-01T19:25:00Z",
            "2026-12-06T19:25:00+é:00",
            "-2026-12-06T19:25:00Z",
        ] {
            assert_eq!(segundos(texto), None, "{texto}");
        }
    }
}
