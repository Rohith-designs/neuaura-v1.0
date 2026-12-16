"""v1.1 reliability, bill versioning, consent and round constraints

Revision ID: 7a9d3c1e2f4b
Revises: 48c23f6215f8
Create Date: 2026-12-16 15:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7a9d3c1e2f4b'
down_revision: Union[str, None] = '48c23f6215f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _col_names(inspector: sa.Inspector, table: str) -> set[str]:
    if table not in inspector.get_table_names():
        return set()
    return {c['name'] for c in inspector.get_columns(table)}


def _has_uq(inspector: sa.Inspector, table: str, name: str) -> bool:
    return any(u.get('name') == name for u in inspector.get_unique_constraints(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    rs_cols = _col_names(inspector, 'restaurant_settings')
    if rs_cols and 'shared_food_runner_mode' not in rs_cols:
        with op.batch_alter_table('restaurant_settings') as batch_op:
            batch_op.add_column(sa.Column('shared_food_runner_mode', sa.Boolean, nullable=False, server_default=sa.false()))

    ss_cols = _col_names(inspector, 'service_sessions')
    if ss_cols:
        with op.batch_alter_table('service_sessions') as batch_op:
            if 'consent_updated_at' not in ss_cols:
                batch_op.add_column(sa.Column('consent_updated_at', sa.DateTime(timezone=True), nullable=True))
            if 'closed_by_user_id' not in ss_cols:
                batch_op.add_column(sa.Column('closed_by_user_id', sa.String(36), nullable=True))
            if 'closure_reason' not in ss_cols:
                batch_op.add_column(sa.Column('closure_reason', sa.String(60), nullable=False, server_default=''))

    ord_cols = _col_names(inspector, 'orders')
    if ord_cols:
        has_uq = _has_uq(inspector, 'orders', 'uq_order_session_round')
        if 'payload_hash' not in ord_cols or not has_uq:
            with op.batch_alter_table('orders') as batch_op:
                if 'payload_hash' not in ord_cols:
                    batch_op.add_column(sa.Column('payload_hash', sa.String(64), nullable=True))
                if not has_uq:
                    batch_op.create_unique_constraint('uq_order_session_round', ['session_id', 'round_number'])

    bill_cols = _col_names(inspector, 'bills')
    if bill_cols:
        with op.batch_alter_table('bills') as batch_op:
            if 'version' not in bill_cols:
                batch_op.add_column(sa.Column('version', sa.Integer, nullable=False, server_default='1'))
            if 'is_stale' not in bill_cols:
                batch_op.add_column(sa.Column('is_stale', sa.Boolean, nullable=False, server_default=sa.false()))
            if 'stale_reason' not in bill_cols:
                batch_op.add_column(sa.Column('stale_reason', sa.Text, nullable=False, server_default=''))
            if 'orders_fingerprint' not in bill_cols:
                batch_op.add_column(sa.Column('orders_fingerprint', sa.String(64), nullable=False, server_default=''))

    pay_cols = _col_names(inspector, 'payments')
    if pay_cols:
        with op.batch_alter_table('payments') as batch_op:
            if 'bill_version' not in pay_cols:
                batch_op.add_column(sa.Column('bill_version', sa.Integer, nullable=False, server_default='1'))
            if 'payload_hash' not in pay_cols:
                batch_op.add_column(sa.Column('payload_hash', sa.String(64), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if 'payments' in inspector.get_table_names():
        cols = _col_names(inspector, 'payments')
        with op.batch_alter_table('payments') as batch_op:
            if 'payload_hash' in cols:
                batch_op.drop_column('payload_hash')
            if 'bill_version' in cols:
                batch_op.drop_column('bill_version')

    if 'bills' in inspector.get_table_names():
        cols = _col_names(inspector, 'bills')
        with op.batch_alter_table('bills') as batch_op:
            for c in ('orders_fingerprint', 'stale_reason', 'is_stale', 'version'):
                if c in cols:
                    batch_op.drop_column(c)

    if 'orders' in inspector.get_table_names():
        cols = _col_names(inspector, 'orders')
        with op.batch_alter_table('orders') as batch_op:
            if _has_uq(inspector, 'orders', 'uq_order_session_round'):
                batch_op.drop_constraint('uq_order_session_round', type_='unique')
            if 'payload_hash' in cols:
                batch_op.drop_column('payload_hash')

    if 'service_sessions' in inspector.get_table_names():
        cols = _col_names(inspector, 'service_sessions')
        with op.batch_alter_table('service_sessions') as batch_op:
            for c in ('closure_reason', 'closed_by_user_id', 'consent_updated_at'):
                if c in cols:
                    batch_op.drop_column(c)

    if 'restaurant_settings' in inspector.get_table_names():
        cols = _col_names(inspector, 'restaurant_settings')
        if 'shared_food_runner_mode' in cols:
            with op.batch_alter_table('restaurant_settings') as batch_op:
                batch_op.drop_column('shared_food_runner_mode')
