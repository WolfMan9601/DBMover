"""Modelos comuns a todos os dialetos de banco de dados."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Column:
    name: str
    type_name: str = ""
    kind: str = "other"          # int, float, decimal, text, blob, date, time,
                                 # timestamp, bool, uuid, json, other
    length: Optional[int] = None
    scale: Optional[int] = None
    precision: Optional[int] = None
    nullable: bool = True
    computed: bool = False
    identity: bool = False
    position: int = 0

    def __str__(self) -> str:
        return f"{self.name} ({self.type_name})"


@dataclass
class ForeignKey:
    name: str
    columns: list[str]
    ref_table: str
    ref_columns: list[str]


@dataclass
class Table:
    name: str
    schema: Optional[str] = None
    kind: str = "table"          # table | view
    columns: list[Column] = field(default_factory=list)
    pk: list[str] = field(default_factory=list)
    fks: list[ForeignKey] = field(default_factory=list)
    row_count: Optional[int] = None

    @property
    def full_name(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name

    def column(self, name: str) -> Optional[Column]:
        low = name.lower()
        for c in self.columns:
            if c.name.lower() == low:
                return c
        return None

    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


@dataclass
class ColumnPair:
    source: str
    target: str


@dataclass
class TablePlan:
    table: str
    schema: Optional[str]
    pairs: list[ColumnPair]
    target_table: Table
    source_table: Table
    missing_in_target: list[str] = field(default_factory=list)   # colunas da origem sem destino
    missing_in_source: list[str] = field(default_factory=list)   # colunas do destino sem origem
    required_without_default: list[str] = field(default_factory=list)
    fill: list = field(default_factory=list)      # [{column, kind: const|seq, value}]
    create_missing: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def key(self) -> list[str]:
        """Colunas de chave usadas para detectar duplicados no destino."""
        pk = [c for c in self.target_table.pk]
        mapped = {p.target.lower() for p in self.pairs}
        return [c for c in pk if c.lower() in mapped]


@dataclass
class TableResult:
    table: str
    status: str = "pending"       # pending | running | ok | warning | error | skipped | cancelled
    source_rows: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    seconds: float = 0.0
    message: str = ""
    errors: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return dict(table=self.table, status=self.status, source_rows=self.source_rows,
                    inserted=self.inserted, updated=self.updated, skipped=self.skipped,
                    failed=self.failed, seconds=round(self.seconds, 2),
                    message=self.message, errors=self.errors[:50])


@dataclass
class TransferOptions:
    conflict: str = "skip"        # skip | update | replace | insert
    batch_size: int = 500
    create_missing_tables: bool = False
    stop_on_error: bool = False
    max_errors: int = 200
    verify: bool = True
    include_views: bool = False
    copy_identity_values: bool = True
    sync_sequences: bool = True
    commit_each_table: bool = True
    lower_case_match: bool = True
    dry_run: bool = False
    # mapeamento de nomes: {"TABELA": {"COL_ORIGEM": "COL_DESTINO"}}
    column_map: dict = field(default_factory=dict)
    # regras de prefixo aplicadas a todas as tabelas: [["PRD_", "PRO_"], ...]
    prefix_map: list = field(default_factory=list)
    # Firebird: desativar triggers da tabela durante a cópia (como numa migração assistida)
    disable_triggers: bool = False
    # preencher colunas sem origem: {"TABELA": {"COLUNA": "valor" | "@seq:NOME_GERADOR"}}
    fill_columns: dict = field(default_factory=dict)


class TransferCancelled(Exception):
    pass


class ConnectionError_(Exception):
    pass
