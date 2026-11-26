"""Strict Read-Only SQL validator and sanitizer for analytics queries."""

from __future__ import annotations

from dataclasses import dataclass

ALLOWED_TABLES: frozenset[str] = frozenset(
    {"products", "customers", "sales", "monthly_kpis"}
)

FORBIDDEN_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "TRUNCATE",
        "REPLACE",
        "GRANT",
        "REVOKE",
        "EXEC",
        "EXECUTE",
        "CALL",
        "MERGE",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "VACUUM",
        "COPY",
        "INTO",
        "PG_SLEEP",
        "PG_TERMINATE_BACKEND",
        "DBLINK",
        "LO_IMPORT",
    }
)

_CLAUSE_TERMINATORS: frozenset[str] = frozenset(
    {
        "WHERE",
        "GROUP",
        "HAVING",
        "ORDER",
        "LIMIT",
        "OFFSET",
        "UNION",
        "INTERSECT",
        "EXCEPT",
        "ON",
        "USING",
        "JOIN",
        "INNER",
        "LEFT",
        "RIGHT",
        "FULL",
        "CROSS",
        "NATURAL",
        "WINDOW",
        "FETCH",
        "FOR",
        "SET",
    }
)


class SQLValidationError(Exception):
    """Raised when a SQL query violates read-only or schema safety rules."""


@dataclass(frozen=True)
class _Token:
    kind: str  # WORD, NUMBER, STRING, QUOTED_IDENT, LPAREN, RPAREN, COMMA, DOT, SYMBOL
    value: str
    start: int
    end: int

    @property
    def upper(self) -> str:
        return self.value.upper()


def _tokenize_and_strip_trailing_semicolon(sql: str) -> tuple[str, list[_Token]]:
    """Tokenize SQL outside comments/multi-statements and strip one trailing semicolon."""
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("SQL query must be a non-empty string.")

    n = len(sql)
    i = 0
    tokens: list[_Token] = []
    semicolon_positions: list[int] = []

    while i < n:
        ch = sql[i]

        if ch.isspace():
            i += 1
            continue

        # Reject comments outside string literals
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            raise SQLValidationError("SQL line comments ('--') are not allowed.")
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            raise SQLValidationError("SQL block comments ('/*') are not allowed.")
        if ch == "*" and i + 1 < n and sql[i + 1] == "/":
            raise SQLValidationError("SQL block comments ('*/') are not allowed.")

        # Single-quoted string literal
        if ch == "'":
            start = i
            i += 1
            closed = False
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise SQLValidationError("Unterminated string literal in SQL query.")
            tokens.append(_Token("STRING", sql[start:i], start, i))
            continue

        # Double-quoted identifier
        if ch == '"':
            start = i
            i += 1
            closed = False
            while i < n:
                if sql[i] == '"':
                    if i + 1 < n and sql[i + 1] == '"':
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                raise SQLValidationError("Unterminated quoted identifier in SQL query.")
            tokens.append(_Token("QUOTED_IDENT", sql[start:i], start, i))
            continue

        if ch == ";":
            semicolon_positions.append(i)
            i += 1
            continue

        if ch == "(":
            tokens.append(_Token("LPAREN", ch, i, i + 1))
            i += 1
            continue
        if ch == ")":
            tokens.append(_Token("RPAREN", ch, i, i + 1))
            i += 1
            continue
        if ch == ",":
            tokens.append(_Token("COMMA", ch, i, i + 1))
            i += 1
            continue
        if ch == ".":
            tokens.append(_Token("DOT", ch, i, i + 1))
            i += 1
            continue

        # Numbers
        if ch.isdigit():
            start = i
            while i < n and (sql[i].isdigit() or sql[i] == "."):
                i += 1
            tokens.append(_Token("NUMBER", sql[start:i], start, i))
            continue

        # Unquoted words / identifiers
        if ch.isalpha() or ch == "_":
            start = i
            while i < n and (sql[i].isalnum() or sql[i] == "_"):
                i += 1
            tokens.append(_Token("WORD", sql[start:i], start, i))
            continue

        # Operators / symbols
        tokens.append(_Token("SYMBOL", ch, i, i + 1))
        i += 1

    if semicolon_positions:
        if len(semicolon_positions) > 1:
            raise SQLValidationError("Multiple SQL statements are not allowed.")
        semi_pos = semicolon_positions[0]
        if sql[semi_pos + 1 :].strip():
            raise SQLValidationError("Multiple SQL statements are not allowed.")
        cleaned = sql[:semi_pos].strip()
        # Re-tokenize cleaned string is unnecessary since semicolon wasn't in tokens
        return cleaned, tokens

    return sql.strip(), tokens


def _unquote_ident(token: _Token) -> str:
    if token.kind == "QUOTED_IDENT":
        return token.value[1:-1].replace('""', '"')
    return token.value


def _extract_cte_names(tokens: list[_Token]) -> tuple[set[str], int]:
    """Validate WITH ... CTEs and return (cte_names, index_after_ctes)."""
    idx = 1  # after WITH
    n = len(tokens)
    cte_names: set[str] = set()

    if idx < n and tokens[idx].kind == "WORD" and tokens[idx].upper == "RECURSIVE":
        idx += 1

    while idx < n:
        if tokens[idx].kind not in ("WORD", "QUOTED_IDENT"):
            raise SQLValidationError("Invalid CTE name in WITH clause.")
        cte_name = _unquote_ident(tokens[idx]).lower()
        cte_names.add(cte_name)
        idx += 1

        # Optional column list: cte(col1, col2)
        if idx < n and tokens[idx].kind == "LPAREN":
            depth = 1
            idx += 1
            while idx < n and depth > 0:
                if tokens[idx].kind == "LPAREN":
                    depth += 1
                elif tokens[idx].kind == "RPAREN":
                    depth -= 1
                idx += 1
            if depth != 0:
                raise SQLValidationError("Unbalanced parentheses in CTE column list.")

        if idx >= n or tokens[idx].kind != "WORD" or tokens[idx].upper != "AS":
            raise SQLValidationError("Expected 'AS' in WITH CTE definition.")
        idx += 1

        # Optional PostgreSQL MATERIALIZED / NOT MATERIALIZED
        if idx < n and tokens[idx].kind == "WORD" and tokens[idx].upper == "NOT":
            idx += 1
        if idx < n and tokens[idx].kind == "WORD" and tokens[idx].upper == "MATERIALIZED":
            idx += 1

        if idx >= n or tokens[idx].kind != "LPAREN":
            raise SQLValidationError("Expected '(' starting CTE subquery.")

        # Walk balanced CTE body and verify it starts with SELECT or WITH
        body_start = idx + 1
        if body_start >= n or tokens[body_start].kind != "WORD" or tokens[body_start].upper not in ("SELECT", "WITH"):
            raise SQLValidationError("CTE body must be a SELECT statement.")

        depth = 1
        idx += 1
        while idx < n and depth > 0:
            if tokens[idx].kind == "LPAREN":
                depth += 1
            elif tokens[idx].kind == "RPAREN":
                depth -= 1
            idx += 1
        if depth != 0:
            raise SQLValidationError("Unbalanced parentheses in WITH CTE.")

        if idx < n and tokens[idx].kind == "COMMA":
            idx += 1
            continue
        break

    if idx >= n or tokens[idx].kind != "WORD" or tokens[idx].upper != "SELECT":
        raise SQLValidationError("WITH query must end with a top-level SELECT statement.")

    return cte_names, idx


def _consume_table_reference(
    tokens: list[_Token], idx: int, allowed_names: set[str]
) -> int:
    """Validate a single table reference at tokens[idx] and return the next index."""
    n = len(tokens)
    if idx >= n:
        raise SQLValidationError("Expected table name after FROM/JOIN.")

    # Subquery: FROM (SELECT ...)
    if tokens[idx].kind == "LPAREN":
        return idx

    if tokens[idx].kind not in ("WORD", "QUOTED_IDENT"):
        raise SQLValidationError(f"Unexpected token '{tokens[idx].value}' in table reference.")

    first = _unquote_ident(tokens[idx])
    idx += 1

    # Schema-qualified table: schema.table
    if idx + 1 < n and tokens[idx].kind == "DOT":
        if tokens[idx + 1].kind not in ("WORD", "QUOTED_IDENT"):
            raise SQLValidationError("Invalid schema-qualified table reference.")
        schema = first.lower()
        table = _unquote_ident(tokens[idx + 1]).lower()
        idx += 2
        if schema != "public" or table not in ALLOWED_TABLES:
            raise SQLValidationError(
                f"Table '{schema}.{table}' is not in the allowed analytics schema."
            )
    else:
        table = first.lower()
        if table not in allowed_names:
            raise SQLValidationError(
                f"Table '{first}' is not in the allowed analytics schema."
            )

    # Skip optional alias: AS alias or alias
    if idx < n and tokens[idx].kind == "WORD" and tokens[idx].upper == "AS":
        idx += 1
        if idx < n and tokens[idx].kind in ("WORD", "QUOTED_IDENT"):
            idx += 1
    elif (
        idx < n
        and tokens[idx].kind in ("WORD", "QUOTED_IDENT")
        and tokens[idx].upper not in _CLAUSE_TERMINATORS
    ):
        idx += 1

    return idx


def _validate_referenced_tables(
    tokens: list[_Token], cte_names: set[str]
) -> None:
    """Ensure every FROM/JOIN table reference resolves to an allowed table or CTE."""
    allowed_names = set(ALLOWED_TABLES) | cte_names
    n = len(tokens)

    # Stack of booleans: True when current paren scope is a SELECT/WITH query block
    query_scope_stack: list[bool] = [True]
    i = 0

    while i < n:
        tok = tokens[i]

        if tok.kind == "LPAREN":
            is_subquery = (
                i + 1 < n
                and tokens[i + 1].kind == "WORD"
                and tokens[i + 1].upper in ("SELECT", "WITH")
            )
            query_scope_stack.append(is_subquery)
            i += 1
            continue

        if tok.kind == "RPAREN":
            if len(query_scope_stack) == 1:
                raise SQLValidationError("Unbalanced closing parenthesis in SQL query.")
            query_scope_stack.pop()
            i += 1
            continue

        if not query_scope_stack[-1] or tok.kind != "WORD":
            i += 1
            continue

        upper = tok.upper
        if upper == "JOIN":
            i = _consume_table_reference(tokens, i + 1, allowed_names)
            continue

        if upper == "FROM":
            i = _consume_table_reference(tokens, i + 1, allowed_names)
            # Handle comma-separated tables in FROM (e.g. FROM products, sales)
            while i < n and tokens[i].kind == "COMMA":
                i = _consume_table_reference(tokens, i + 1, allowed_names)
            continue

        i += 1

    if len(query_scope_stack) != 1:
        raise SQLValidationError("Unbalanced parentheses in SQL query.")


def _enforce_limit(cleaned_sql: str, tokens: list[_Token], max_rows: int) -> str:
    """Append LIMIT max_rows if absent, or cap an existing top-level LIMIT."""
    depth = 0
    limit_idx: int | None = None

    for idx, tok in enumerate(tokens):
        if tok.kind == "LPAREN":
            depth += 1
        elif tok.kind == "RPAREN":
            depth -= 1
        elif depth == 0 and tok.kind == "WORD" and tok.upper == "LIMIT":
            limit_idx = idx

    if limit_idx is None:
        return f"{cleaned_sql} LIMIT {max_rows}"

    val_idx = limit_idx + 1
    if val_idx >= len(tokens):
        raise SQLValidationError("Invalid LIMIT clause.")

    val_tok = tokens[val_idx]
    if val_tok.kind == "WORD" and val_tok.upper == "ALL":
        return f"{cleaned_sql[:val_tok.start]}{max_rows}{cleaned_sql[val_tok.end:]}"

    if val_tok.kind == "NUMBER":
        try:
            requested = int(val_tok.value)
        except ValueError as exc:
            raise SQLValidationError("LIMIT value must be an integer.") from exc
        if requested <= 0:
            raise SQLValidationError("LIMIT value must be a positive integer.")
        if requested > max_rows:
            return f"{cleaned_sql[:val_tok.start]}{max_rows}{cleaned_sql[val_tok.end:]}"
        return cleaned_sql

    raise SQLValidationError("LIMIT must be a positive integer or ALL.")


def validate_readonly_sql(sql: str, max_rows: int = 500) -> str:
    """Validate that a SQL query is strictly read-only and return sanitized SQL with LIMIT."""
    if max_rows < 1:
        raise ValueError("max_rows must be >= 1.")

    cleaned_sql, tokens = _tokenize_and_strip_trailing_semicolon(sql)
    if not tokens:
        raise SQLValidationError("SQL query must not be empty.")

    first = tokens[0]
    if first.kind != "WORD" or first.upper not in ("SELECT", "WITH"):
        raise SQLValidationError("Only SELECT or WITH read-only queries are allowed.")

    # Reject forbidden keywords outside string literals / quoted identifiers
    for idx, tok in enumerate(tokens):
        if tok.kind == "WORD" and tok.upper in FORBIDDEN_KEYWORDS:
            if (
                tok.upper == "INTO"
                and idx + 1 < len(tokens)
                and tokens[idx + 1].kind == "WORD"
                and tokens[idx + 1].upper == "OUTFILE"
            ):
                raise SQLValidationError("Forbidden SQL clause detected: INTO OUTFILE.")
            raise SQLValidationError(f"Forbidden SQL keyword detected: {tok.upper}.")

    cte_names: set[str] = set()
    if first.upper == "WITH":
        cte_names, _ = _extract_cte_names(tokens)

    _validate_referenced_tables(tokens, cte_names)
    return _enforce_limit(cleaned_sql, tokens, max_rows)
