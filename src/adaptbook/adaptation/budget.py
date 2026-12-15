"""Teto de custo por livro, seguro com chamadas simultâneas (ADR-0013)."""

import threading


class Budget:
    """Reserva o pior caso de cada atividade antes do envio, para nunca passar do teto.

    Exemplo: ``Budget(teto=5.0, ja_gasto=1.2).reserve(0.16)``.
    """

    def __init__(self, ceiling: float, already_spent: float) -> None:
        self._lock = threading.Lock()
        self._ceiling = ceiling
        self._reserved = 0.0
        self.book_total = already_spent
        self.run_total = 0.0
        self.stop_reason = ""

    def reserve(self, amount: float) -> bool:
        """Separa o valor se ele cabe no teto; depois de uma parada, nada mais cabe.

        Exemplo: ``budget.reserve(0.16)``.
        """

        with self._lock:
            if self.stop_reason:
                return False
            if self.book_total + self._reserved + amount > self._ceiling:
                self.stop_reason = f"teto de US$ {self._ceiling:.2f} por livro atingido"
                return False
            self._reserved += amount
            return True

    def settle(self, reserved: float, spent: float) -> None:
        """Troca a reserva pelo gasto real da atividade.

        Exemplo: ``budget.settle(0.16, 0.07)``.
        """

        with self._lock:
            self._reserved -= reserved
            self.book_total += spent
            self.run_total += spent

    def stop(self, reason: str) -> None:
        """Para a rodada; vale o primeiro motivo.

        Exemplo: ``budget.stop("rodada cancelada")``.
        """

        with self._lock:
            self.stop_reason = self.stop_reason or reason
