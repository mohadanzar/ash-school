"""Student management: admissions, students, guardians, class allocation, promotions."""
from fastapi import APIRouter

from app.modules.students import admissions, csvio, enrollments, guardians, students

router = APIRouter(tags=["students"])
# csvio first: /students/export and /students/import must match before /students/{student_id}
router.include_router(csvio.router)
router.include_router(admissions.router)
router.include_router(students.router)
router.include_router(guardians.router)
router.include_router(enrollments.router)
