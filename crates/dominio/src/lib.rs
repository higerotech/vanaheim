//! Dominio de Vanaheim: las reglas del sistema, sin E/S.
//!
//! Aquí viven las reglas que se prueban sin hardware (architecture.md, principio 2): la lista cerrada de acciones,
//! la política de bloqueo del PIN, la máquina de estados de la energía, el parser de URD1 y la detección de llegadas
//! de agua. Cada una llega con su tarea. La E/S (GPIO, ssh, HTTP, SQLite, serie y journald) queda en los adaptadores
//! del borde, fuera de este crate.
#![forbid(unsafe_code)]

pub mod cabecera;
pub mod estado;
pub mod sondeo;
