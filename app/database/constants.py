# Обмежено, щоб зависла база даних не накопичувала запити: запит чекає на з'єднання
# щонайбільше POOL_TIMEOUT, а жоден вираз не виконується довше за тайм-аут нижче.
POOL_SIZE = 10
MAX_OVERFLOW = 10
POOL_TIMEOUT = 5
CONNECT_TIMEOUT = 5
STATEMENT_TIMEOUT_MS = 10_000

# Іменовані зовнішні ключі, щоб міграції могли їх видаляти.
NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}
