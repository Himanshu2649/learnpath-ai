"""course color, combined plans with stored membership, one-time local-data import

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29 21:06:19.809298

Backward compatible: every existing table, column and row keeps working. Existing single-course
plans get one study_plan_courses row each (the backfill), so from now on "which courses does this
plan schedule" is always answered by that table.
"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMBINED = sa.text('course_id IS NULL')
LOCAL_IMPORT = sa.text("kind = 'import_local_data'")


def _uuid(value) -> uuid.UUID:
    """A raw SELECT gives UUID objects on PostgreSQL but 32-character text on SQLite."""
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def upgrade() -> None:
    with op.batch_alter_table('background_tasks', schema=None) as batch_op:
        batch_op.create_index('uq_background_tasks_one_local_import', ['user_id'], unique=True,
                              postgresql_where=LOCAL_IMPORT, sqlite_where=LOCAL_IMPORT)

    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('color', sa.String(length=20), nullable=True))

    with op.batch_alter_table('study_plans', schema=None) as batch_op:
        batch_op.add_column(sa.Column('course_mode', sa.String(length=16),
                                      server_default='course', nullable=False))
        batch_op.alter_column('course_id', existing_type=sa.Uuid(), nullable=True)
        batch_op.create_index('uq_study_plans_one_combined', ['user_id'], unique=True,
                              postgresql_where=COMBINED, sqlite_where=COMBINED)

    memberships = op.create_table(
        'study_plan_courses',
        sa.Column('plan_id', sa.Uuid(), nullable=False),
        sa.Column('course_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['courses.id'],
                                name=op.f('fk_study_plan_courses_course_id_courses'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['plan_id'], ['study_plans.id'],
                                name=op.f('fk_study_plan_courses_plan_id_study_plans'),
                                ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'],
                                name=op.f('fk_study_plan_courses_user_id_users'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_study_plan_courses')),
        sa.UniqueConstraint('user_id', 'course_id', name='uq_study_plan_courses_user_course'),
    )
    with op.batch_alter_table('study_plan_courses', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_study_plan_courses_course_id'), ['course_id'],
                              unique=False)
        batch_op.create_index(batch_op.f('ix_study_plan_courses_plan_id'), ['plan_id'],
                              unique=False)

    # Backfill: each existing (single-course) plan becomes a member row at position 0.
    # IDs are made in Python so this works the same on SQLite and PostgreSQL.
    bind = op.get_bind()
    plans = bind.execute(sa.text(
        'SELECT id, user_id, course_id FROM study_plans WHERE course_id IS NOT NULL')).all()
    now = datetime.now(UTC)
    if plans:
        op.bulk_insert(memberships, [
            {'id': uuid.uuid4(), 'plan_id': _uuid(plan_id), 'course_id': _uuid(course_id),
             'user_id': _uuid(user_id), 'position': 0, 'created_at': now, 'updated_at': now}
            for plan_id, user_id, course_id in plans])


def downgrade() -> None:
    # course_id becomes NOT NULL again: combined plans (course_id NULL) can't survive that.
    op.execute("DELETE FROM plan_tasks WHERE plan_id IN "
               "(SELECT id FROM study_plans WHERE course_id IS NULL)")
    op.execute("DELETE FROM study_plans WHERE course_id IS NULL")
    with op.batch_alter_table('study_plan_courses', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_study_plan_courses_plan_id'))
        batch_op.drop_index(batch_op.f('ix_study_plan_courses_course_id'))
    op.drop_table('study_plan_courses')

    with op.batch_alter_table('study_plans', schema=None) as batch_op:
        batch_op.drop_index('uq_study_plans_one_combined', postgresql_where=COMBINED,
                            sqlite_where=COMBINED)
        batch_op.alter_column('course_id', existing_type=sa.Uuid(), nullable=False)
        batch_op.drop_column('course_mode')

    with op.batch_alter_table('courses', schema=None) as batch_op:
        batch_op.drop_column('color')

    with op.batch_alter_table('background_tasks', schema=None) as batch_op:
        batch_op.drop_index('uq_background_tasks_one_local_import',
                            postgresql_where=LOCAL_IMPORT, sqlite_where=LOCAL_IMPORT)
