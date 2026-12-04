from aiogram.fsm.state import State, StatesGroup


class OrderNote(StatesGroup):
    waiting = State()


class QuestionReport(StatesGroup):
    waiting = State()


class InviteLabel(StatesGroup):
    waiting = State()


class StudentSearch(StatesGroup):
    waiting = State()


class ServiceForm(StatesGroup):
    title = State()
    description = State()
    price = State()


class ManualPoints(StatesGroup):
    amount = State()
    comment = State()


class OrderComment(StatesGroup):
    waiting = State()


class QuestionOff(StatesGroup):
    waiting = State()
