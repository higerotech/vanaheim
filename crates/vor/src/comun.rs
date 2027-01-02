//! Lo que comparten el hilo que dibuja y los que escuchan. Cada uno deja aquí lo último que sabe, sin colas: si la
//! terminal se atasca, nada se acumula y al volver se dibuja lo más reciente.

use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

use time::OffsetDateTime;

use crate::estado::Mensaje;

/// Con más tiempo sin un mensaje legible, lo último que se supo ya no es actual (ADR-0002, punto 5).
pub const VIGENCIA: Duration = Duration::from_secs(10);

/// Lo que hay que saber para dibujar.
#[derive(Debug, Clone)]
pub struct Visto {
    /// El último mensaje que se entendió, y cuándo llegó.
    pub ultimo: Option<(Arc<Mensaje>, Instant)>,
    /// La hora local del Pi cuando llegó.
    pub hora: OffsetDateTime,
    /// Después llegó otro que no se entiende.
    pub ilegible: bool,
    /// Por qué no hay conexión.
    pub corte: Option<String>,
    /// La terminal cambió de tamaño: lo que hubiera en ella ya no vale, aunque el tamaño vuelva a ser el mismo.
    pub repintar: bool,
    /// El código con el que hay que terminar.
    pub salir: Option<u8>,
    novedad: bool,
}

impl Visto {
    /// Cuánto hace del último mensaje legible.
    pub fn edad(&self, ahora: Instant) -> Option<Duration> {
        let (_, llegada) = self.ultimo.as_ref()?;
        Some(ahora.saturating_duration_since(*llegada))
    }

    /// Lo que falta para que la antigüedad cambie de segundo.
    pub fn hasta_el_siguiente_segundo(&self, ahora: Instant) -> Duration {
        let fraccion = self.edad(ahora).unwrap_or_default().subsec_millis();
        Duration::from_millis(u64::from(1001 - fraccion))
    }
}

pub struct Comun {
    visto: Mutex<Visto>,
    aviso: Condvar,
}

pub static COMUN: Comun = Comun {
    visto: Mutex::new(Visto {
        ultimo: None,
        hora: OffsetDateTime::UNIX_EPOCH,
        ilegible: false,
        corte: None,
        repintar: false,
        salir: None,
        novedad: false,
    }),
    aviso: Condvar::new(),
};

impl Comun {
    /// Un hilo que falla termina el programa (`terminal::abrir`), así que nunca queda un dato a medias que temer.
    pub fn bloquear(&self) -> MutexGuard<'_, Visto> {
        self.visto.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// Cambia algo y despierta a quien dibuja.
    pub fn anotar(&self, cambio: impl FnOnce(&mut Visto)) {
        let mut visto = self.bloquear();
        cambio(&mut visto);
        visto.novedad = true;
        self.aviso.notify_one();
    }

    /// Pide terminar. Vale el primer código.
    pub fn salir(&self, codigo: u8) {
        self.anotar(|v| {
            v.salir.get_or_insert(codigo);
        });
    }

    /// Lo que hay que dibujar ahora. Se copia para no retener a los demás mientras se dibuja.
    pub fn tomar(&self) -> Visto {
        let mut visto = self.bloquear();
        let copia = visto.clone();
        visto.novedad = false;
        visto.repintar = false;
        copia
    }

    /// Espera una novedad, como mucho `plazo`.
    pub fn esperar(&self, plazo: Duration) {
        let visto = self.bloquear();
        drop(
            self.aviso
                .wait_timeout_while(visto, plazo, |v| !v.novedad)
                .unwrap_or_else(PoisonError::into_inner),
        );
    }
}
