import re

HOURS_LABEL = re.compile(r"Години відсутності", re.IGNORECASE)

# Лише оператори, чиї «оновлені» дописи містять тільки залишок доби, передають його у
# `day_post`: в інших («ОНОВЛЕНО ГПВ» у Запоріжжі) оновлення — повний список.
UPDATE_PATTERN = re.compile(r"оновлен", re.IGNORECASE)
