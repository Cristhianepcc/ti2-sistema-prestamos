-- Cierra el puente Reserva -> Prestamo: agrega el estado ATENDIDA (la reserva
-- ya se convirtió en préstamo) y la columna que guarda el plazo de recogida
-- tras confirmar. create_all no altera tablas/tipos existentes; esta
-- migración completa el esquema previo.
ALTER TYPE estado_reserva ADD VALUE IF NOT EXISTS 'ATENDIDA';
ALTER TABLE reserva ADD COLUMN IF NOT EXISTS fecha_limite_recogida TIMESTAMPTZ;
