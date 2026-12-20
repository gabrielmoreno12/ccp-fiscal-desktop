"""Explicit capabilities by assessment year. No fallback to a previous year."""
import re
from dataclasses import dataclass

@dataclass(frozen=True)
class Exercise:
    rules: str | None
    dispatch: bool = False

EXERCISES = {2026: Exercise('2026.1', True), 2027: Exercise(None)}

def rules_for(year):
    item = EXERCISES.get(year)
    if not item or not item.rules:
        raise ValueError('Competência sem tabela validada')
    return item.rules

def approved_period(period):
    if not isinstance(period, str) or not re.fullmatch(r'(0[1-9]|1[0-2])/[0-9]{4}', period):
        return False
    exercise = EXERCISES.get(int(period[-4:]))
    return bool(exercise and exercise.rules and exercise.dispatch)
