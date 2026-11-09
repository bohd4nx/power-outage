from datetime import datetime
from typing import Annotated

from fastapi import Depends
from pydantic import AfterValidator

from app.utils.dates.constants import TIMEZONE
from app.utils.dates.methods import now

# У сховищі лежать абсолютні моменти (timestamptz); усе, що показується, — київський
# час: той самий момент з київським зсувом.
KyivDatetime = Annotated[
    datetime, AfterValidator(lambda value: value.astimezone(TIMEZONE))
]

# Один момент на запит: його ж отримують усі читання, тож ETag і тіло відповіді
# рахуються для того самого часу, а тест підміняє його одним
# `dependency_overrides[now]`.
Moment = Annotated[datetime, Depends(now)]
