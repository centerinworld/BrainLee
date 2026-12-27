#!/usr/bin/env python3
"""Bounded, resumable classification backfill; caller supplies the connection."""
import argparse
from news.classification import ensure_category_schema, backfill

def main():
    p=argparse.ArgumentParser(); p.add_argument('--limit', type=int, default=200); a=p.parse_args()
    from db_compat import connect_primary_db
    conn=connect_primary_db(readonly=False); ensure_category_schema(conn)
    print(backfill(conn, a.limit))
    conn.close()
if __name__ == '__main__': main()
