"""OAuth 2.1 sign-in for MCP hosts: clients, grants and access tokens

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13 12:10:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('oauth_clients',
    sa.Column('client_id', sa.String(length=512), nullable=False),
    sa.Column('client_name', sa.String(length=100), nullable=True),
    sa.Column('redirect_uris', sa.Text(), nullable=False),
    sa.Column('auth_method', sa.String(length=30), server_default='none', nullable=False),
    sa.Column('secret_hash', sa.String(length=64), nullable=True),
    sa.Column('is_metadata_doc', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('fetched_at', sa.Float(), nullable=True),
    sa.PrimaryKeyConstraint('client_id', name=op.f('pk_oauth_clients'))
    )
    op.create_table('oauth_grants',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('client_id', sa.String(length=512), nullable=False),
    sa.Column('client_name', sa.String(length=100), nullable=True),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('bot_id', sa.BigInteger(), nullable=True),
    sa.Column('resource', sa.Text(), nullable=False),
    sa.Column('scope', sa.String(length=200), nullable=False),
    sa.Column('redirect_host', sa.String(length=255), nullable=True),
    sa.Column('refresh_hash', sa.String(length=64), nullable=True),
    sa.Column('prev_refresh_hash', sa.String(length=64), nullable=True),
    sa.Column('rotated_at', sa.Float(), nullable=True),
    sa.Column('refresh_expires_at', sa.Float(), nullable=False),
    sa.Column('created_at', sa.Float(), nullable=False),
    sa.Column('last_used_at', sa.Float(), nullable=True),
    sa.Column('revoked_at', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['bot_id'], ['bots.id'], name=op.f('fk_oauth_grants_bot_id_bots'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['client_id'], ['oauth_clients.client_id'], name=op.f('fk_oauth_grants_client_id_oauth_clients'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_oauth_grants_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_oauth_grants')),
    sa.UniqueConstraint('refresh_hash', name=op.f('uq_oauth_grants_refresh_hash'))
    )
    op.create_index(op.f('ix_oauth_grants_bot_id'), 'oauth_grants', ['bot_id'], unique=False)
    op.create_index(op.f('ix_oauth_grants_client_id'), 'oauth_grants', ['client_id'], unique=False)
    op.create_index(op.f('ix_oauth_grants_prev_refresh_hash'), 'oauth_grants', ['prev_refresh_hash'], unique=False)
    op.create_index(op.f('ix_oauth_grants_user_id'), 'oauth_grants', ['user_id'], unique=False)
    op.create_table('oauth_access_tokens',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('grant_id', sa.BigInteger(), nullable=False),
    sa.Column('expires_at', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['grant_id'], ['oauth_grants.id'], name=op.f('fk_oauth_access_tokens_grant_id_oauth_grants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('token_hash', name=op.f('pk_oauth_access_tokens'))
    )
    op.create_index(op.f('ix_oauth_access_tokens_grant_id'), 'oauth_access_tokens', ['grant_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_oauth_access_tokens_grant_id'), table_name='oauth_access_tokens')
    op.drop_table('oauth_access_tokens')
    op.drop_index(op.f('ix_oauth_grants_user_id'), table_name='oauth_grants')
    op.drop_index(op.f('ix_oauth_grants_prev_refresh_hash'), table_name='oauth_grants')
    op.drop_index(op.f('ix_oauth_grants_client_id'), table_name='oauth_grants')
    op.drop_index(op.f('ix_oauth_grants_bot_id'), table_name='oauth_grants')
    op.drop_table('oauth_grants')
    op.drop_table('oauth_clients')
