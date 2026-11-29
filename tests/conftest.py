import pytest

from helpers import make_plan
from long_horizon_eval import parse_plan


@pytest.fixture
def plan():
    return parse_plan(make_plan())
