"""SQL of router.py, moved out of the route (architecture of 20/12/2026)."""
from __future__ import annotations

from sqlalchemy import text



class PostgresNotificationsDesk:
    def __init__(self, connection):
        self.connection = connection

    def select_notifications(self, params):
        return self.connection.execute(text('SELECT id,category,title,body,created_at,read_at FROM notifications WHERE school_id=:sid AND user_id=:uid ORDER BY created_at DESC LIMIT 100'), params).all()

    def update_notifications(self, params):
        return self.connection.execute(text('UPDATE notifications SET read_at=coalesce(read_at,now()) WHERE id=:id AND school_id=:sid AND user_id=:uid RETURNING id,read_at'), params).first()

    def select_school_memberships(self, params):
        return self.connection.execute(text('SELECT 1 FROM school_memberships WHERE school_id=:sid AND user_id=:uid AND active=true'), params).first()

    def insert_notifications(self, params):
        return self.connection.execute(text('INSERT INTO notifications(school_id,user_id,category,title,body) VALUES(:sid,:uid,:cat,:title,:body) RETURNING id,created_at'), params).first()
