"""Imports every model so Base.metadata knows all tables (used by Alembic, seeding and tests)."""
from app.core.database import Base  # noqa: F401
from app.modules.academics.models import *  # noqa: F401,F403
from app.modules.activities.models import *  # noqa: F401,F403
from app.modules.administration.models import *  # noqa: F401,F403
from app.modules.ai.models import *  # noqa: F401,F403
from app.modules.communication.models import *  # noqa: F401,F403
from app.modules.finance.models import *  # noqa: F401,F403
from app.modules.students.models import *  # noqa: F401,F403
from app.modules.teachers.models import *  # noqa: F401,F403
