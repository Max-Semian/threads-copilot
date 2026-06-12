"""add prospect hunter tables

Revision ID: 0bb8f8cfd01d
Revises: bab1769ab986
Create Date: 2026-06-12 12:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0bb8f8cfd01d'
down_revision: Union[str, Sequence[str], None] = 'bab1769ab986'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- prospects ---
    op.create_table(
        'prospects',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('threads_user_id', sa.String(255), nullable=False),
        sa.Column('username', sa.String(255), nullable=True),
        sa.Column('bio', sa.Text(), nullable=True),
        sa.Column('follower_count', sa.Integer(), default=0),
        sa.Column('trigger_keyword', sa.String(255), nullable=False),
        sa.Column('trigger_keyword_category', sa.String(50), nullable=True),
        sa.Column('trigger_post_id', sa.String(255), nullable=False),
        sa.Column('trigger_post_text', sa.Text(), nullable=True),
        sa.Column('trigger_post_replies_count', sa.Integer(), default=0),
        sa.Column('trigger_language', sa.String(10), default='en'),
        sa.Column('score', sa.Integer(), default=0),
        sa.Column('score_breakdown', sa.Text(), nullable=True),
        sa.Column('intent_level', sa.Enum('hot', 'warm', 'cold', name='intentlevel'), default='cold'),
        sa.Column('status', sa.Enum('new', 'review', 'approved', 'contacted', 'converted', 'ignored', name='prospectstatus'), default='new'),
        sa.Column('outreach_count', sa.Integer(), default=0),
        sa.Column('last_contacted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_prospects_threads_user_id', 'prospects', ['threads_user_id'])
    op.create_index('ix_prospects_status', 'prospects', ['status'])

    # --- outreach_attempts ---
    op.create_table(
        'outreach_attempts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('prospect_id', sa.Integer(), nullable=False),
        sa.Column('post_id', sa.String(255), nullable=False),
        sa.Column('reply_text', sa.Text(), nullable=True),
        sa.Column('status', sa.Enum('draft', 'approved', 'sent', 'rejected', name='outreachstatus'), default='draft'),
        sa.Column('threads_reply_id', sa.String(255), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['prospect_id'], ['prospects.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_outreach_attempts_prospect_id', 'outreach_attempts', ['prospect_id'])
    op.create_index('ix_outreach_attempts_status', 'outreach_attempts', ['status'])

    # --- keyword_searches ---
    op.create_table(
        'keyword_searches',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('keyword', sa.String(255), nullable=False),
        sa.Column('category', sa.Enum('themes_plugins', 'automation', 'seo_tool', 'migration', name='keywordcategory'), nullable=False),
        sa.Column('language', sa.Enum('en', 'ru', 'multi', name='keywordlanguage'), default='en'),
        sa.Column('priority', sa.Enum('high', 'medium', 'low', name='keywordpriority'), default='medium'),
        sa.Column('enabled', sa.Boolean(), default=True),
        sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('results_count', sa.Integer(), default=0),
        sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('keyword'),
    )
    op.create_index('ix_keyword_searches_keyword', 'keyword_searches', ['keyword'])

    # --- blocklist ---
    op.create_table(
        'blocklist',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('threads_user_id', sa.String(255), nullable=False),
        sa.Column('username', sa.String(255), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('threads_user_id'),
    )
    op.create_index('ix_blocklist_threads_user_id', 'blocklist', ['threads_user_id'])

    # --- negative_keywords ---
    op.create_table(
        'negative_keywords',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('keyword', sa.String(255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('keyword'),
    )


def downgrade() -> None:
    op.drop_table('negative_keywords')
    op.drop_table('blocklist')
    op.drop_table('keyword_searches')
    op.drop_table('outreach_attempts')
    op.drop_table('prospects')
    op.execute('DROP TYPE IF EXISTS intentlevel')
    op.execute('DROP TYPE IF EXISTS prospectstatus')
    op.execute('DROP TYPE IF EXISTS outreachstatus')
    op.execute('DROP TYPE IF EXISTS keywordcategory')
    op.execute('DROP TYPE IF EXISTS keywordlanguage')
    op.execute('DROP TYPE IF EXISTS keywordpriority')