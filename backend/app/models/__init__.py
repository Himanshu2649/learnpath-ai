"""Import every model so `Base.metadata` knows all tables (Alembic autogenerate relies on this)."""

from app.models.activity_event import ActivityEvent
from app.models.background_task import BackgroundTask
from app.models.chat import ChatConversation, ChatMessage
from app.models.course import Course
from app.models.course_member import CourseMember
from app.models.learner_profile import LearnerProfile
from app.models.learning_path_node import LearningPathNode
from app.models.lesson import Lesson
from app.models.lesson_notes import LessonNotes
from app.models.lesson_progress import LessonProgress
from app.models.lesson_topic import LessonTopic
from app.models.module import Module
from app.models.password_reset import PasswordResetToken
from app.models.plan_task import PlanTask
from app.models.playlist import Playlist
from app.models.quiz import Quiz
from app.models.quiz_attempt import QuizAttempt
from app.models.quiz_attempt_answer import QuizAttemptAnswer
from app.models.quiz_question import QuizQuestion
from app.models.study_plan import StudyPlan
from app.models.study_plan_course import StudyPlanCourse
from app.models.study_session import StudySession
from app.models.topic import Topic
from app.models.transcript import Transcript
from app.models.user import User

__all__ = [
    "ActivityEvent", "BackgroundTask", "ChatConversation", "ChatMessage", "Course",
    "CourseMember",
    "LearnerProfile", "LearningPathNode", "Lesson",
    "LessonNotes", "LessonProgress", "LessonTopic", "Module", "PasswordResetToken", "PlanTask",
    "Playlist", "Quiz",
    "QuizAttempt", "QuizAttemptAnswer", "QuizQuestion", "StudyPlan", "StudyPlanCourse",
    "StudySession", "Topic",
    "Transcript", "User",
]
