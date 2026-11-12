# Cambios del esquema de la base de datos (Alembic)

Desde noviembre de 2026, cada cambio del esquema (tablas, columnas, índices) es
una **revisión de Alembic** en `backend/migrations/versions/`. La aplicación las
aplica sola al arrancar, después de `_migrate_schema()` de `app/main.py`.

## Cómo encaja con lo que ya había

- `_migrate_schema()` sigue ejecutándose en cada arranque, como siempre. Crea y
  mantiene todo el esquema anterior a Alembic. **No hay que añadirle nada nuevo.**
- La revisión `0001_baseline` no cambia nada: solo marca ese punto. En una base
  sin historial de Alembic (staging y producción la primera vez), el arranque crea
  la tabla `alembic_version` y anota `0001_baseline`. No hay que ejecutar nada a
  mano en Railway.
- Cada revisión nueva se aplica una sola vez, en orden. Si una falla, la
  aplicación no arranca: no debe funcionar con un esquema que no espera.

## Añadir un cambio

```bash
cd backend
DATABASE_URL=postgresql://...   # una base local o una copia, nunca producción
alembic revision -m "castle: add foo to castle_games"
```

Edite el fichero creado en `migrations/versions/`: `upgrade()` hace el cambio y
`downgrade()` lo deshace. Cambie también el modelo en `app/models.py` o
`app/castle/models.py`. Después:

```bash
alembic upgrade head     # aplicarlo a su base local
pytest                   # las pruebas, en SQLite y (con CASTLE_TEST_DATABASE_URL) en Postgres
```

Los cambios que deban funcionar en SQLite y en Postgres pueden usar
`op.batch_alter_table`, que `env.py` ya activa para SQLite.

**Cada revisión debe comprobar antes de actuar** (por ejemplo, que la columna
no exista ya). Las bases que se crean desde los modelos (las pruebas, la
integración continua, las copias del reproductor) ya tienen todo cuando Alembic
se ejecuta, porque `create_all` construye antes los modelos actuales. Ver
`0002_castle_command_hash_parts.py`. Una prueba lo exige.

## Trampas conocidas

- **No confíe a ciegas en `--autogenerate`.** Compara los modelos con la base y
  propone cambios, pero la base de producción se formó durante años con DDL a mano
  y no coincide del todo con los modelos. Por ejemplo, `users.role` es `VARCHAR(20)`
  en la base y `Enum` en el modelo: una revisión autogenerada propondría convertirla.
  Revise siempre el fichero generado y quite lo que no sea su cambio.
- `alembic check` lista esas diferencias. Antes de la primera revisión real,
  conviene ejecutarlo contra una copia de staging para conocerlas.
- Nunca edite una revisión que ya se aplicó en staging o en producción: añada otra.

## Comprobar el estado

```bash
cd backend
DATABASE_URL=... alembic current    # en qué revisión está esa base
DATABASE_URL=... alembic history    # la cadena de revisiones
```
