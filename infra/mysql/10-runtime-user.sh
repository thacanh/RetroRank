#!/bin/bash
set -euo pipefail

if [[ ! "$DB_PASSWORD" =~ ^[A-Za-z0-9]{24,128}$ ]]; then
  printf '%s\n' 'DB_PASSWORD must be 24–128 alphanumeric characters.' >&2
  exit 1
fi

if [[ ! "$MYSQL_DATABASE" =~ ^[a-z][a-z0-9_]{1,62}$ ]]; then
  printf '%s\n' 'MYSQL_DATABASE must be a lowercase identifier.' >&2
  exit 1
fi

MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --protocol=socket -u root <<SQL
CREATE USER 'rr_app'@'%' IDENTIFIED BY '${DB_PASSWORD}';
GRANT SELECT, INSERT, UPDATE, DELETE ON ${MYSQL_DATABASE}.* TO 'rr_app'@'%';
SQL
