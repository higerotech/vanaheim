//! La terminal: entrar en ella, escribir sin quedarse atascado y dejarla como estaba, pase lo que pase (AC-114).

use std::fs::{File, OpenOptions};
use std::io::{self, ErrorKind, IsTerminal, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::sync::{Mutex, MutexGuard, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

use ratatui::backend::CrosstermBackend;
use ratatui::crossterm::cursor::{Hide, Show};
use ratatui::crossterm::event::{self, Event, KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use ratatui::crossterm::queue;
use ratatui::crossterm::style::{Attribute, SetAttribute};
use ratatui::crossterm::terminal::{EnterAlternateScreen, LeaveAlternateScreen};
use ratatui::layout::Rect;
use ratatui::{Terminal, TerminalOptions, Viewport};
use rustix::fs::OFlags;
use rustix::termios::{
    OptionalActions, QueueSelector, Termios, tcflush, tcgetattr, tcgetwinsize, tcsetattr,
};
use signal_hook::consts::{SIGCONT, SIGHUP, SIGINT, SIGQUIT, SIGTERM, SIGWINCH};
use signal_hook::iterator::Signals;

use crate::comun::COMUN;

pub type Pantalla = Terminal<CrosstermBackend<Salida>>;

/// La terminal y sus modos de antes, mientras sea de Vör. Quien la restaura se la lleva: ya no se escribe nada más.
static TERMINAL: Mutex<Option<(File, Termios)>> = Mutex::new(None);

/// Una terminal que no lee (un ssh atascado) se vuelve a probar pasado este tiempo.
const ESPERA: Duration = Duration::from_millis(5);
/// Lo que se espera a esa terminal al salir, antes de tirar lo que tenga pendiente.
const DESPEDIDA: Duration = Duration::from_millis(300);
/// Más allá se deja en blanco: el tamaño lo dice la terminal, y cada celda ocupa memoria.
const MAXIMO: (u16, u16) = (600, 250);

fn bloquear() -> MutexGuard<'static, Option<(File, Termios)>> {
    TERMINAL.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Prepara la terminal. Las señales y el aviso de pánico van antes que ningún cambio: desde aquí, todo final la restaura.
pub fn abrir() -> io::Result<Pantalla> {
    if !(io::stdin().is_terminal() && io::stdout().is_terminal()) {
        return Err(io::Error::other(
            "la entrada y la salida tienen que ser una terminal",
        ));
    }
    // Aparte de la salida estándar, para que no esperar sea cosa de Vör y no de quien comparta esa salida.
    let tty = OpenOptions::new()
        .read(true)
        .write(true)
        .custom_flags((OFlags::NONBLOCK | OFlags::NOCTTY).bits().cast_signed())
        .open("/dev/tty")?;
    let antes = tcgetattr(&tty)?;
    let senales = Signals::new([SIGCONT, SIGHUP, SIGINT, SIGQUIT, SIGTERM, SIGWINCH])?;
    thread::spawn(|| atender(senales));
    let avisar = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |fallo| {
        restaurar();
        avisar(fallo);
        std::process::exit(101);
    }));

    let mut crudos = antes.clone();
    crudos.make_raw();
    let mut terminal = bloquear();
    let (tty, _) = terminal.insert((tty, antes));
    tcsetattr(&*tty, OptionalActions::Now, &crudos)?;
    drop(terminal);

    let mut salida = Salida(Vec::new());
    queue!(salida, EnterAlternateScreen, Hide)?;
    // Con el tamaño que diga `area`: el que pregunta ratatui, si la terminal ya no existe, lanza un proceso (tput).
    let viewport = Viewport::Fixed(Rect::ZERO);
    Terminal::with_options(CrosstermBackend::new(salida), TerminalOptions { viewport })
}

/// Devuelve la terminal como estaba. Solo hace algo la primera vez; las demás esperan a que acabe.
pub fn restaurar() {
    let mut terminal = bloquear();
    let Some((mut tty, antes)) = terminal.take() else {
        return;
    };
    let mut fin = Vec::new();
    let _ = queue!(
        fin,
        SetAttribute(Attribute::Reset),
        Show,
        LeaveAlternateScreen
    );
    let mut pendiente = fin.as_slice();
    let inicio = Instant::now();
    let mut tirado = false;
    while !pendiente.is_empty() {
        match tty.write(pendiente) {
            Ok(n) => pendiente = &pendiente[n..],
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(e) if e.kind() == ErrorKind::WouldBlock && inicio.elapsed() < 2 * DESPEDIDA => {
                if !tirado && inicio.elapsed() > DESPEDIDA {
                    let _ = tcflush(&tty, QueueSelector::OFlush);
                    tirado = true;
                }
                thread::sleep(ESPERA);
            }
            Err(_) => break,
        }
    }
    let _ = tcsetattr(&tty, OptionalActions::Now, &antes);
}

/// Lo que mide la terminal.
///
/// # Errors
///
/// Si la terminal ya no existe.
pub fn area() -> io::Result<Rect> {
    let medida = match &*bloquear() {
        Some((tty, _)) => tcgetwinsize(tty)?,
        None => return Err(ErrorKind::BrokenPipe.into()),
    };
    let (columnas, filas) = MAXIMO;
    Ok(Rect::new(
        0,
        0,
        medida.ws_col.min(columnas),
        medida.ws_row.min(filas),
    ))
}

/// Lo que ratatui escribe, que sale de una vez en cada `flush`.
///
/// Nunca falla: ratatui escribe también al soltar la pantalla, cuando ya no se puede contar un error. Si la terminal ha
/// desaparecido, pide salir; si no lee, espera hasta que alguien lo pida, y entonces lo pendiente se pierde.
pub struct Salida(Vec<u8>);

impl Write for Salida {
    fn write(&mut self, datos: &[u8]) -> io::Result<usize> {
        self.0.extend_from_slice(datos);
        Ok(datos.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        let mut pendiente = self.0.as_slice();
        while !pendiente.is_empty() {
            // Se suelta entre un envío y otro: si falla otro hilo, tiene que poder restaurarla.
            let enviado = match &mut *bloquear() {
                Some((tty, _)) => tty.write(pendiente),
                None => break,
            };
            match enviado {
                Ok(n) => pendiente = &pendiente[n..],
                Err(e) if e.kind() == ErrorKind::Interrupted => {}
                Err(e) if e.kind() == ErrorKind::WouldBlock => {
                    if COMUN.bloquear().salir.is_some() {
                        break;
                    }
                    thread::sleep(ESPERA);
                }
                Err(_) => {
                    COMUN.salir(1);
                    break;
                }
            }
        }
        self.0.clear();
        Ok(())
    }
}

fn atender(mut senales: Signals) {
    for senal in senales.forever() {
        match senal {
            // Al volver de una parada, la pantalla puede ser la de otro programa.
            SIGWINCH | SIGCONT => COMUN.anotar(|v| v.repintar = true),
            _ => COMUN.salir(u8::try_from(128 + senal).unwrap_or(1)),
        }
    }
}

/// Lee las teclas hasta que una pide salir. En su propio hilo: con una secuencia a medias, crossterm espera el resto.
pub fn teclado() {
    loop {
        match event::read() {
            Ok(Event::Key(tecla)) if es_salir(tecla) => return COMUN.salir(0),
            Ok(_) => {}
            Err(_) => return COMUN.salir(1),
        }
    }
}

fn es_salir(tecla: KeyEvent) -> bool {
    tecla.kind == KeyEventKind::Press
        && matches!(
            (tecla.code, tecla.modifiers),
            (KeyCode::Char('q'), KeyModifiers::NONE) | (KeyCode::Char('c'), KeyModifiers::CONTROL)
        )
}
