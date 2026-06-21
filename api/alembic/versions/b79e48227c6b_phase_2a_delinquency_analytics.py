"""phase 2a delinquency + analytics

Revision ID: b79e48227c6b
Revises: 7a4e9dbeac3e
Create Date: 2026-06-21 15:37:00.212811
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'b79e48227c6b'
down_revision: str | None = '7a4e9dbeac3e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# New enum types (created once). Reused types (status) reference create_type=False.
delinquency_enum = postgresql.ENUM(
    'current', 'sma_0', 'sma_1', 'sma_2', 'npa', 'written_off',
    name='delinquency_bucket', create_type=False,
)
npa_enum = postgresql.ENUM('sub_standard', 'doubtful', 'loss', name='npa_class', create_type=False)
lifecycle_enum = postgresql.ENUM(
    'penal_charged', 'ptp_open', 'ptp_kept', 'ptp_broken', 'restructured', 'ots_offered',
    'ots_settled', name='lifecycle_state', create_type=False,
)
status_enum = postgresql.ENUM(
    'active', 'promise_to_pay', 'partially_paid', 'paid', 'settled', 'disputed', 'in_legal',
    'written_off', name='status', create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    # Create only the genuinely new enum types (status already exists from Phase 1).
    delinquency_enum.create(bind, checkfirst=True)
    npa_enum.create(bind, checkfirst=True)
    lifecycle_enum.create(bind, checkfirst=True)

    op.create_table(
        'borrowers',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('lender_id', sa.BigInteger(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('phone_e164', sa.String(length=20), nullable=False),
        sa.Column('email', sa.String(length=200), nullable=True),
        sa.Column('region', sa.String(length=80), nullable=False),
        sa.Column('worst_bucket', delinquency_enum, nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['lender_id'], ['lenders.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_borrowers_lender', 'borrowers', ['lender_id'], unique=False)

    op.create_table(
        'product_config',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('lender_id', sa.BigInteger(), nullable=False),
        sa.Column('product', sa.String(length=60), nullable=False),
        sa.Column('sma_0_max', sa.Integer(), nullable=False),
        sa.Column('sma_1_max', sa.Integer(), nullable=False),
        sa.Column('sma_2_max', sa.Integer(), nullable=False),
        sa.Column('npa_doubtful_months', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['lender_id'], ['lenders.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('lender_id', 'product', name='uq_product_per_lender'),
    )

    op.create_table(
        'account_state_daily',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('snapshot_date', sa.Date(), nullable=False),
        sa.Column('account_id', sa.String(length=64), nullable=False),
        sa.Column('borrower_id', sa.BigInteger(), nullable=True),
        sa.Column('lender_id', sa.BigInteger(), nullable=False),
        sa.Column('product', sa.String(length=60), nullable=False),
        sa.Column('region', sa.String(length=80), nullable=False),
        sa.Column('delinquency_bucket', delinquency_enum, nullable=False),
        sa.Column('dpd', sa.Integer(), nullable=False),
        sa.Column('outstanding', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('status', status_enum, nullable=False),
        sa.Column('vintage_months', sa.Integer(), nullable=False),
        sa.Column('is_contacted_today', sa.Boolean(), nullable=False),
        sa.Column('ptp_open', sa.Boolean(), nullable=False),
        sa.Column('paid_today', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['accounts.account_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('account_id', 'snapshot_date', name='uq_account_snapshot'),
    )
    op.create_index('ix_asd_account_date', 'account_state_daily', ['account_id', 'snapshot_date'])
    op.create_index(
        'ix_asd_lender_date_bucket',
        'account_state_daily',
        ['lender_id', 'snapshot_date', 'delinquency_bucket'],
    )

    # New columns on accounts. NOT NULL columns carry a server_default so they apply to the
    # existing rows; the seeder overwrites with real values. Defaults left in place (harmless).
    op.add_column('accounts', sa.Column('borrower_id', sa.BigInteger(), nullable=True))
    op.add_column(
        'accounts',
        sa.Column('product', sa.String(length=60), nullable=False, server_default='personal_loan'),
    )
    op.add_column(
        'accounts',
        sa.Column('delinquency_bucket', delinquency_enum, nullable=False, server_default='current'),
    )
    op.add_column(
        'accounts',
        sa.Column('facility_bucket', delinquency_enum, nullable=False, server_default='current'),
    )
    op.add_column('accounts', sa.Column('npa_class', npa_enum, nullable=True))
    op.add_column('accounts', sa.Column('npa_since', sa.Date(), nullable=True))
    op.add_column('accounts', sa.Column('delinquency_since', sa.Date(), nullable=True))
    op.add_column('accounts', sa.Column('lifecycle_state', lifecycle_enum, nullable=True))
    op.add_column('accounts', sa.Column('opened_on', sa.Date(), nullable=True))
    op.add_column(
        'accounts',
        sa.Column('paid_today', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        'accounts',
        sa.Column('contacted_today', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index('ix_accounts_borrower', 'accounts', ['borrower_id'], unique=False)
    op.create_index('ix_accounts_delinquency', 'accounts', ['delinquency_bucket'], unique=False)
    op.create_foreign_key(
        'fk_accounts_borrower', 'accounts', 'borrowers', ['borrower_id'], ['id'], ondelete='CASCADE'
    )

    op.add_column('strategy_rungs', sa.Column('delinquency_bucket', delinquency_enum, nullable=True))
    op.alter_column('strategy_rungs', 'risk_bucket', existing_type=postgresql.ENUM(
        'self_cure', 'low', 'medium', 'high', 'willful', name='risk_bucket'), nullable=True)
    op.drop_index(op.f('ix_rung_lookup'), table_name='strategy_rungs')
    op.create_index(
        'ix_rung_lookup', 'strategy_rungs', ['lender_id', 'delinquency_bucket', 'rung_index']
    )


def downgrade() -> None:
    bind = op.get_bind()
    op.drop_index('ix_rung_lookup', table_name='strategy_rungs')
    op.create_index(
        op.f('ix_rung_lookup'), 'strategy_rungs', ['lender_id', 'risk_bucket', 'rung_index']
    )
    op.alter_column('strategy_rungs', 'risk_bucket', existing_type=postgresql.ENUM(
        'self_cure', 'low', 'medium', 'high', 'willful', name='risk_bucket'), nullable=False)
    op.drop_column('strategy_rungs', 'delinquency_bucket')

    op.drop_constraint('fk_accounts_borrower', 'accounts', type_='foreignkey')
    op.drop_index('ix_accounts_delinquency', table_name='accounts')
    op.drop_index('ix_accounts_borrower', table_name='accounts')
    for col in (
        'contacted_today', 'paid_today', 'opened_on', 'lifecycle_state', 'delinquency_since',
        'npa_since', 'npa_class', 'facility_bucket', 'delinquency_bucket', 'product', 'borrower_id',
    ):
        op.drop_column('accounts', col)

    op.drop_index('ix_asd_lender_date_bucket', table_name='account_state_daily')
    op.drop_index('ix_asd_account_date', table_name='account_state_daily')
    op.drop_table('account_state_daily')
    op.drop_table('product_config')
    op.drop_index('ix_borrowers_lender', table_name='borrowers')
    op.drop_table('borrowers')

    lifecycle_enum.drop(bind, checkfirst=True)
    npa_enum.drop(bind, checkfirst=True)
    delinquency_enum.drop(bind, checkfirst=True)
