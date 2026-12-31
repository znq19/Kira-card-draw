"""KiraAI card-draw plugin: one draw_cards tool for drawing and listing cards."""

from __future__ import annotations

import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

from core.chat import MessageChain
from core.chat.message_elements import Image
from core.plugin import BasePlugin, Priority, logger, on, register
from core.prompt_manager import Prompt

from .cards import (
    Card,
    DrawError,
    PoolRegistry,
    build_registry,
    draw_random,
    filter_cards,
    parse_bool,
    parse_card_spec,
    parse_count,
    parse_exclusions,
    parse_range_spec,
    resolve_card_back,
    scan_card_backs,
)
from .images import compose_flip_gif, compose_images


def _load_plugin_id() -> str:
    manifest = Path(__file__).resolve().parent / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        plugin_id = data.get("plugin_id")
        if isinstance(plugin_id, str) and plugin_id.strip():
            return plugin_id.strip()
    except (OSError, ValueError):
        pass
    return Path(__file__).resolve().parent.name


PLUGIN_ID = _load_plugin_id()
BUNDLED_PRESETS_DIR = Path(__file__).resolve().parent / "presets"
BUNDLED_BACKS_DIR = BUNDLED_PRESETS_DIR / "backs"
DEFAULT_ENABLED_POOLS = ["mi_poker"]
DEFAULT_EXCLUDED_CARDS = ["mi_poker/方片4"]
DEFAULT_CARD_BACKS = ["mi_poker"]
DEFAULT_FLIP_ANIMATION = True
DEFAULT_FLIP_TIME = 0.8
DEFAULT_FACE_DISPLAY_TIME = 5.5
LIST_RANGE_CAP = 200
MAX_FLIP_CARDS = 20

TOOL_DESCRIPTION = (
    '抽牌/查牌工具。action="draw"（默认）抽牌；action="list" 查询牌池/卡名。'
    "抽牌：pool/pools 选牌池（不填用默认牌池）；count 张数；"
    'mode="merge" 合并抽（默认），mode="separate" 按 counts 每池各抽；'
    "cards 指定抽（序号/范围/卡名，单牌池，绕过排除）；"
    'exclude 临时排除（"牌池/卡名" 或 "卡名"）。'
    '查询：action="list" 不填 pool 列牌池；填 pool 列卡名，'
    "range 可写 all、1-10、7-8、1,2,5。"
    "send_image 默认 true：抽完直接发卡图到当前会话（配置开启 flip_animation 时发翻牌 GIF）；"
    "若结果提示已发送，不要再用 <file>/<img> 标签重复发送。"
    "卡名=文件名去扩展名并去掉开头「数字_」排序前缀；排除只按精确卡名，扩展名不算。"
)

TOOL_PARAMS = {
    "type": "object",
    "properties": {
        "action": {
            "type": "string",
            "enum": ["draw", "list"],
            "default": "draw",
            "description": "draw=抽牌（默认）；list=查询牌池/卡名",
        },
        "pool": {
            "type": "string",
            "description": "牌池名。draw 时指定单个牌池；list 时查看该牌池。draw 不填用默认牌池；list 不填列出所有已启用牌池",
        },
        "pools": {
            "type": "array",
            "items": {"type": "string"},
            "description": "draw 时指定多个牌池（与 pool 二选一）",
        },
        "count": {
            "type": "integer",
            "minimum": 1,
            "default": 1,
            "description": "随机抽几张；merge 是总张数，separate 且没给 counts 时是每池各抽几张",
        },
        "counts": {
            "type": "array",
            "items": {"type": "integer", "minimum": 1},
            "description": "separate 时与 pools 一一对应的每池张数",
        },
        "mode": {
            "type": "string",
            "enum": ["merge", "separate"],
            "default": "merge",
            "description": "merge=合并牌堆一起抽（默认）；separate=每个牌池各抽各的（只传 counts 不传 mode 时自动按 separate）",
        },
        "cards": {
            "type": "string",
            "description": "指定抽牌（不随机）：序号/范围/卡名，如 1-10、7-8、1,2,5、1-3,7,方片4、愚者.png；要求单个牌池",
        },
        "exclude": {
            "type": "array",
            "items": {"type": "string"},
            "description": "本次临时排除，格式：牌池/卡名 或 卡名；不写入配置",
        },
        "send_image": {
            "type": "boolean",
            "default": True,
            "description": "抽完是否直接把卡图发到当前会话，默认 true",
        },
        "range": {
            "type": "string",
            "default": "all",
            "description": "list 时列卡范围：all/全部（默认）、1-10、7-8、1,2,5",
        },
    },
    "required": [],
}


def _config_path() -> Path:
    from core.utils.path_utils import get_config_path

    return get_config_path() / "plugins" / f"{PLUGIN_ID}.json"


def _cache_dir() -> Path:
    from core.utils.path_utils import get_data_path

    return get_data_path() / "temp" / PLUGIN_ID


def _rel_data_path(path: Path) -> str:
    from core.utils.path_utils import get_data_path

    try:
        return (
            "data/"
            + path.resolve().relative_to(Path(get_data_path()).resolve()).as_posix()
        )
    except ValueError:
        return str(path)


def _find_pool_name(pools: dict, raw: str) -> str | None:
    if raw in pools:
        return raw
    folded = raw.casefold()
    for name in pools:
        if name.casefold() == folded:
            return name
    return None


class CardDrawPlugin(BasePlugin):
    """Draw and list cards from poker, tarot and custom image pools."""

    def __init__(self, ctx, cfg: dict) -> None:
        super().__init__(ctx, cfg)
        self._enabled_raw: list[str] = list(DEFAULT_ENABLED_POOLS)
        self._blacklist_raw: list[str] = []
        self._excluded_raw: list[str] = list(DEFAULT_EXCLUDED_CARDS)
        self._card_backs_raw: list[str] = list(DEFAULT_CARD_BACKS)
        self._flip_animation: bool = DEFAULT_FLIP_ANIMATION
        self._flip_time: float = DEFAULT_FLIP_TIME
        self._face_display_time: float = DEFAULT_FACE_DISPLAY_TIME
        self._signature: tuple | None = None
        self._loaded_from_file = False
        self._registry_cache: tuple[tuple, PoolRegistry] | None = None
        self._excluded_cache: tuple[PoolRegistry, tuple, set] | None = None
        self._backs_cache: tuple[tuple, dict[str, Path]] | None = None
        self._send_locks: dict[str, asyncio.Lock] = {}
        self._data_root: Path | None = None
        self._custom_pools_root: Path | None = None
        self._custom_backs_dir: Path | None = None

    async def initialize(self) -> None:
        self._apply_config(self._initial_cfg())
        self._refresh_from_file(force=True)
        self._custom_root()
        registry = self._get_registry(logger.warning)
        total = sum(len(p.cards) for p in registry.pools.values())
        logger.info(
            "Card draw plugin initialized: pools=%s default=%s cards=%d excluded=%s",
            list(registry.pools),
            registry.default_pool,
            total,
            self._excluded_raw,
        )

    async def terminate(self) -> None:
        self._signature = None
        self._registry_cache = None
        self._excluded_cache = None
        self._send_locks.clear()
        self._data_root = None
        self._custom_pools_root = None
        self._custom_backs_dir = None
        self._backs_cache = None

    def _initial_cfg(self) -> dict:
        return self.plugin_cfg if isinstance(self.plugin_cfg, dict) else {}

    def _config_list(self, value: object, default: list[str], name: str) -> list[str]:
        if value is None:
            return list(default)
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        if isinstance(value, (list, tuple)):
            out: list[str] = []
            for item in value:
                if isinstance(item, str) and item.strip():
                    out.append(item.strip())
                else:
                    logger.warning("%s 中的项应为字符串，已忽略 %r", name, item)
            return out
        logger.warning("%s 应为列表，实际为 %r，已改用默认值 %s", name, value, default)
        return list(default)

    def _config_bool(self, value: object, default: bool, name: str) -> bool:
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            text = value.strip().casefold()
            if text in ("true", "1", "yes", "y", "on", "是", "开"):
                return True
            if text in ("false", "0", "no", "n", "off", "否", "关", ""):
                return False
        logger.warning("%s 应为布尔值，实际为 %r，已改用默认 %s", name, value, default)
        return default

    def _config_float(
        self,
        value: object,
        default: float,
        name: str,
        minimum: float | None = None,
        maximum: float | None = None,
    ) -> float:
        if value is None:
            return default
        try:
            if isinstance(value, bool):
                raise TypeError
            number = float(value)
        except (TypeError, ValueError):
            logger.warning(
                "%s 应为数字，实际为 %r，已改用默认 %s", name, value, default
            )
            return default
        if minimum is not None and number < minimum:
            logger.warning("%s 不能小于 %s，已按 %s 处理", name, minimum, minimum)
            number = minimum
        if maximum is not None and number > maximum:
            logger.warning("%s 不能大于 %s，已按 %s 处理", name, maximum, maximum)
            number = maximum
        return number

    def _apply_config(self, cfg: dict) -> None:
        self._enabled_raw = self._config_list(
            cfg.get("enabled_pools"), DEFAULT_ENABLED_POOLS, "enabled_pools"
        )
        self._blacklist_raw = self._config_list(
            cfg.get("blacklist_pools"), [], "blacklist_pools"
        )
        self._excluded_raw = self._config_list(
            cfg.get("excluded_cards"), DEFAULT_EXCLUDED_CARDS, "excluded_cards"
        )
        self._card_backs_raw = self._config_list(
            cfg.get("card_backs"), DEFAULT_CARD_BACKS, "card_backs"
        )
        self._flip_animation = self._config_bool(
            cfg.get("flip_animation"), DEFAULT_FLIP_ANIMATION, "flip_animation"
        )
        self._flip_time = self._config_float(
            cfg.get("flip_time"), DEFAULT_FLIP_TIME, "flip_time", 0.2, 3.0
        )
        self._face_display_time = self._config_float(
            cfg.get("face_display_time"),
            DEFAULT_FACE_DISPLAY_TIME,
            "face_display_time",
            5.0,
            None,
        )
        self._registry_cache = None
        self._excluded_cache = None
        self._backs_cache = None

    def _refresh_from_file(self, force: bool = False) -> None:
        path = _config_path()
        try:
            st = os.stat(path)
        except FileNotFoundError:
            if self._loaded_from_file:
                self._apply_config(self._initial_cfg())
                self._loaded_from_file = False
            self._signature = None
            return
        except OSError as exc:
            logger.warning("无法读取插件配置文件状态 %s: %s", path, exc)
            return
        signature = (st.st_mtime_ns, st.st_size, st.st_ino)
        if not force and signature == self._signature:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            logger.warning(
                "插件配置文件 %s 读取失败，继续使用上一份配置: %s", path, exc
            )
            self._signature = signature
            return
        if not isinstance(data, dict):
            logger.warning("插件配置文件 %s 不是 JSON 对象，继续使用上一份配置", path)
            self._signature = signature
            return
        if not (
            not self._loaded_from_file
            and self._signature is None
            and data == self._initial_cfg()
        ):
            self._apply_config(data)
        self._loaded_from_file = True
        self._signature = signature

    def _plugin_data_dir(self) -> Path:
        if self._data_root is not None:
            return self._data_root
        data_dir = None
        try:
            data_dir = self.ctx.get_plugin_data_dir() if self.ctx is not None else None
        except Exception as exc:  # noqa: BLE001 - defensive
            logger.warning("无法获取插件数据目录: %s", exc)
        if data_dir is None:
            from core.utils.path_utils import get_data_path

            data_dir = get_data_path() / "plugin_data" / PLUGIN_ID
        path = Path(data_dir)
        path.mkdir(parents=True, exist_ok=True)
        self._data_root = path
        return path

    def _custom_root(self) -> Path:
        if self._custom_pools_root is not None:
            return self._custom_pools_root
        root = self._plugin_data_dir() / "pools"
        root.mkdir(parents=True, exist_ok=True)
        self._custom_pools_root = root
        return root

    def _custom_backs_root(self) -> Path:
        if self._custom_backs_dir is not None:
            return self._custom_backs_dir
        root = self._plugin_data_dir() / "backs"
        root.mkdir(parents=True, exist_ok=True)
        self._custom_backs_dir = root
        return root

    def _backs_signature(self) -> tuple:
        parts = []
        for root in (BUNDLED_BACKS_DIR, self._custom_backs_root()):
            try:
                parts.append(f"{root}:{root.stat().st_mtime_ns}")
            except OSError:
                parts.append(f"{root}:missing")
            try:
                children = sorted(root.iterdir(), key=lambda p: p.name)
            except OSError:
                children = []
            for child in children:
                if child.is_file():
                    try:
                        parts.append(
                            f"{child.name}:{child.stat().st_mtime_ns}:{child.stat().st_size}"
                        )
                    except OSError:
                        parts.append(f"{child.name}:missing")
        return tuple(parts)

    def _get_backs(self, warn) -> dict[str, Path]:
        signature = self._backs_signature()
        if self._backs_cache is not None and self._backs_cache[0] == signature:
            return self._backs_cache[1]
        backs = scan_card_backs(
            [BUNDLED_BACKS_DIR, self._custom_backs_root()], warn=warn
        )
        self._backs_cache = (signature, backs)
        return backs

    def _registry_signature(self) -> tuple:
        parts = [
            json.dumps(self._enabled_raw, ensure_ascii=False, sort_keys=True),
            json.dumps(self._blacklist_raw, ensure_ascii=False, sort_keys=True),
        ]
        for root in (BUNDLED_PRESETS_DIR, self._custom_root()):
            try:
                parts.append(f"{root}:{root.stat().st_mtime_ns}")
            except OSError:
                parts.append(f"{root}:missing")
            try:
                children = sorted(root.iterdir(), key=lambda p: p.name)
            except OSError:
                children = []
            for child in children:
                if child.is_dir():
                    try:
                        parts.append(f"{child.name}:{child.stat().st_mtime_ns}")
                    except OSError:
                        parts.append(f"{child.name}:missing")
        return tuple(parts)

    def _get_registry(self, warn) -> PoolRegistry:
        signature = self._registry_signature()
        if self._registry_cache is not None and self._registry_cache[0] == signature:
            return self._registry_cache[1]
        registry = build_registry(
            BUNDLED_PRESETS_DIR,
            self._custom_root(),
            self._enabled_raw,
            self._blacklist_raw,
            warn=warn,
        )
        self._registry_cache = (signature, registry)
        self._excluded_cache = None
        return registry

    def _config_exclusions(self, registry: PoolRegistry) -> set[tuple[str, str]]:
        key = tuple(self._excluded_raw)
        if (
            self._excluded_cache is not None
            and self._excluded_cache[0] is registry
            and self._excluded_cache[1] == key
        ):
            return self._excluded_cache[2]
        excluded = parse_exclusions(self._excluded_raw, registry, warn=logger.warning)
        self._excluded_cache = (registry, key, excluded)
        return excluded

    def _format_pool_list(self, registry: PoolRegistry) -> str:
        excluded = self._config_exclusions(registry)
        header = (
            f"已启用牌池（默认：{registry.default_pool}）："
            if registry.default_pool
            else "已启用牌池："
        )
        lines = [header]
        for index, (name, pool) in enumerate(registry.pools.items(), 1):
            total = len(pool.cards)
            drawable = len(filter_cards(pool, excluded))
            desc = {
                "mi_poker": "Minis Shen 专属牌组",
                "poker": "内置扑克牌（English pattern）",
                "tarot": "内置百年经典塔罗",
            }.get(name)
            prefix = f"{index}. {name}："
            if desc:
                prefix += desc + "，"
            if drawable == total:
                lines.append(prefix + f"{total} 张")
            else:
                lines.append(prefix + f"{drawable} 张可抽 / {total} 张")
        return "\n".join(lines)

    def _handle_list(
        self, registry: PoolRegistry, pool: object, range_spec: object
    ) -> str:
        if not registry.pools:
            return "没有可用的牌池。请检查 enabled_pools / blacklist_pools。"
        if pool is None or (isinstance(pool, str) and not pool.strip()):
            return self._format_pool_list(registry)
        if not isinstance(pool, str):
            raise DrawError("pool 必须是字符串")
        pool_name = _find_pool_name(registry.pools, pool.strip())
        if pool_name is None:
            return (
                f"牌池 {pool} 未启用或不存在。可用牌池：{'、'.join(registry.pools)}。"
            )
        pool_obj = registry.pools[pool_name]
        total = len(pool_obj.cards)
        if range_spec is None:
            range_spec = "all"
        if not isinstance(range_spec, str):
            raise DrawError("range 必须是字符串")
        text = range_spec.strip()
        all_requested = (not text) or text.casefold() in ("all", "全部", "所有")
        indices = parse_range_spec(text or "all", total)
        excluded = self._config_exclusions(registry)
        capped = False
        if len(indices) > LIST_RANGE_CAP:
            indices = indices[:LIST_RANGE_CAP]
            capped = True
        if all_requested and not capped:
            header = f"牌池 {pool_name}（共 {total} 张）："
        elif capped:
            header = (
                f"牌池 {pool_name}（共 {total} 张，显示前 {LIST_RANGE_CAP} 条；"
                "用 range 分段查看其余）："
            )
        else:
            header = f"牌池 {pool_name}（共 {total} 张，显示 {text}）："
        lines = [header]
        for index in indices:
            card = pool_obj.cards[index - 1]
            mark = "（已排除）" if (pool_name, card.name) in excluded else ""
            lines.append(f"{index}. {card.name}{mark}")
        return "\n".join(lines)

    def _resolve_selected_pools(
        self, registry: PoolRegistry, pool: object, pools: object
    ) -> list[str]:
        if isinstance(pools, (list, tuple)) and len(pools) == 0:
            pools = None
        if isinstance(pool, str) and not pool.strip():
            pool = None
        if pool is not None and pools is not None:
            raise DrawError("pool 和 pools 只能传一个")
        entries: list[str] = []
        if pools is not None:
            if isinstance(pools, str):
                pools = [pools]
            if not isinstance(pools, (list, tuple)):
                raise DrawError("pools 必须是字符串数组")
            for item in pools:
                if not isinstance(item, str):
                    raise DrawError("pools 中的项必须是字符串")
                if item.strip():
                    entries.append(item.strip())
        elif pool is not None:
            if not isinstance(pool, str):
                raise DrawError("pool 必须是字符串")
            if pool.strip():
                entries.append(pool.strip())
        if not entries:
            if registry.default_pool is None:
                raise DrawError("没有默认牌池，请用 pool 或 pools 指定牌池")
            entries = [registry.default_pool]
        selected: list[str] = []
        for entry in entries:
            canonical = _find_pool_name(registry.pools, entry)
            if canonical is None:
                raise DrawError(
                    f"牌池 {entry} 未启用或不存在。可用牌池："
                    f"{'、'.join(registry.pools)}。"
                )
            if canonical not in selected:
                selected.append(canonical)
        return selected

    @staticmethod
    def _format_specific(cards: list[Card], pool_name: str) -> str:
        lines = [f"从牌池 {pool_name} 指定抽取 {len(cards)} 张："]
        lines.extend(f"{i}. {c.name}" for i, c in enumerate(cards, 1))
        return "\n".join(lines)

    @staticmethod
    def _format_single(cards: list[Card], pool_name: str, available: int) -> str:
        lines = [f"抽到 {len(cards)} 张牌（牌池：{pool_name}，可抽 {available} 张）："]
        lines.extend(f"{i}. {c.name}" for i, c in enumerate(cards, 1))
        return "\n".join(lines)

    @staticmethod
    def _format_merge(
        cards: list[Card],
        selected: list[str],
        available: int,
        name_counts: Counter,
    ) -> str:
        lines = [
            (
                f"从合并牌池（{' + '.join(selected)}，共 {available} 张）"
                f"抽到 {len(cards)} 张："
            )
        ]
        for i, card in enumerate(cards, 1):
            label = card.name
            if name_counts[card.name] > 1:
                label += f"（{card.pool}）"
            lines.append(f"{i}. {label}")
        return "\n".join(lines)

    @staticmethod
    def _format_separate(groups: list[tuple[str, list[Card], int]]) -> str:
        blocks: list[str] = []
        for pool_name, cards, available in groups:
            lines = [f"牌池 {pool_name} 抽到 {len(cards)} 张（可抽 {available} 张）："]
            lines.extend(f"{i}. {c.name}" for i, c in enumerate(cards, 1))
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    def _normalize_exclude(self, exclude: object) -> list[str]:
        if exclude is None:
            return []
        if isinstance(exclude, str):
            exclude = [exclude]
        if not isinstance(exclude, (list, tuple)):
            raise DrawError("exclude 必须是字符串数组")
        entries: list[str] = []
        for item in exclude:
            if not isinstance(item, str):
                raise DrawError("exclude 中的项必须是字符串")
            if item.strip():
                entries.append(item.strip())
        return entries

    def _cleanup_locks(self) -> None:
        if len(self._send_locks) <= 128:
            return
        for key, lock in list(self._send_locks.items()):
            if not lock.locked():
                self._send_locks.pop(key, None)

    async def _send_drawn_images(
        self,
        event,
        cards: list[Card],
        want_image: bool,
        selected: list[str] | None = None,
    ) -> str:
        if not want_image:
            return "\n未发送卡图（send_image=false）。"
        if not cards:
            return "\n没有可生成的卡图。"
        if event is None:
            return "\n当前没有可发送的会话，未发送卡图。"
        supported = getattr(event, "supported_elements", None)
        if supported is not None and "img" not in supported:
            return "\n当前会话不支持图片，未发送卡图。"
        session = getattr(event, "source_session", None) or getattr(
            event, "session", None
        )
        if session is None:
            return "\n当前没有可发送的会话，未发送卡图。"
        flip_path: Path | None = None
        if self._flip_animation and selected and len(cards) <= MAX_FLIP_CARDS:
            backs = self._get_backs(logger.warning)
            back_path = resolve_card_back(
                selected[0],
                self._card_backs_raw,
                backs,
                warn=logger.warning,
            )
            if back_path is not None:
                try:
                    flip_path = await asyncio.to_thread(
                        compose_flip_gif,
                        cards,
                        back_path,
                        _cache_dir() / "flip",
                        flip_time=self._flip_time,
                        face_display_time=self._face_display_time,
                        warn=logger.warning,
                    )
                except ImportError:
                    return "\n未安装 Pillow，无法生成翻牌卡图。"
                except Exception as exc:  # noqa: BLE001 - fall back to static image
                    logger.warning("生成翻牌卡图失败，改用静态图: %s", exc)
                    flip_path = None
        try:
            if flip_path is not None:
                paths = [flip_path]
                mime = "image/gif"
                kind = "翻牌卡图"
            else:
                paths = await asyncio.to_thread(
                    compose_images, cards, _cache_dir(), logger.warning
                )
                mime = "image/webp"
                kind = "卡图"
        except ImportError:
            return "\n未安装 Pillow，无法生成卡图。"
        except Exception as exc:  # noqa: BLE001 - image errors must not fail the tool
            logger.warning("生成卡图失败: %s", exc)
            return f"\n生成卡图失败：{exc}"

        sid = (
            getattr(event, "sid", None)
            or getattr(session, "sid", None)
            or getattr(session, "internal_id", None)
            or str(id(session))
        )
        lock = self._send_locks.get(sid)
        if lock is None:
            lock = asyncio.Lock()
            self._send_locks[sid] = lock
        ok = 0
        errors: list[str] = []
        failed_paths: list[Path] = []
        async with lock:
            for path in paths:
                try:
                    result = await self.ctx.send_message_chain(
                        session,
                        MessageChain([Image(str(path), mime=mime, name=path.name)]),
                    )
                    if getattr(result, "ok", False):
                        ok += 1
                    else:
                        errors.append(str(getattr(result, "err", "") or "未知错误"))
                        failed_paths.append(path)
                except Exception as exc:  # noqa: BLE001 - report send failure
                    logger.warning("发送卡图失败: %s", exc)
                    errors.append(str(exc))
                    failed_paths.append(path)
        self._cleanup_locks()

        if ok == len(paths):
            return f"\n本次抽到的牌已合成为 {ok} 张{kind}，并发送到当前会话。"
        rel = _rel_data_path(failed_paths[0]) if failed_paths else ""
        status = "但发送失败" if ok == 0 else "但部分发送失败"
        message = (
            f"\n本次抽到的牌已合成为 {len(paths)} 张{kind}，{status}"
            f"（成功 {ok}/{len(paths)} 张）："
            f"{'；'.join(errors[:3]) or '未知错误'}。"
        )
        if rel:
            message += (
                f"图片已生成：{rel}\n"
                f'如需兜底，可用 <file type="image">{rel}</file> 发送。'
            )
        return message

    async def _handle_draw(
        self,
        event,
        registry: PoolRegistry,
        *,
        pool: object,
        pools: object,
        count: object,
        counts: object,
        mode: object,
        cards: object,
        exclude: object,
        send_image: object,
    ) -> str:
        if not registry.pools:
            raise DrawError("没有可用的牌池，请检查 enabled_pools / blacklist_pools")
        selected = self._resolve_selected_pools(registry, pool, pools)
        want_image = parse_bool(send_image, "send_image", True)

        if cards is not None:
            if not isinstance(cards, str):
                raise DrawError("cards 必须是字符串")
            if len(selected) != 1:
                raise DrawError("cards 指定抽只能用于单个牌池，请用 pool 指定")
            pool_obj = registry.pools[selected[0]]
            picked = parse_card_spec(cards, pool_obj)
            result = self._format_specific(picked, selected[0])
            return result + await self._send_drawn_images(
                event, picked, want_image, selected
            )

        if mode is None or (isinstance(mode, str) and not mode.strip()):
            mode_text = "separate" if counts is not None else "merge"
        elif isinstance(mode, str):
            mode_text = mode.strip().lower()
        else:
            raise DrawError("mode 只能是 merge 或 separate")
        if mode_text not in ("merge", "separate"):
            raise DrawError("mode 只能是 merge 或 separate")

        temp_entries = self._normalize_exclude(exclude)
        temp_warnings: list[str] = []
        temp_excluded = parse_exclusions(
            temp_entries, registry, warn=temp_warnings.append
        )
        excluded = self._config_exclusions(registry) | temp_excluded

        if mode_text == "merge":
            if counts is not None:
                raise DrawError(
                    "merge 模式不能使用 counts；要固定每池张数请用 separate"
                )
            want = parse_count(count)
            pool_cards: list[Card] = []
            for name in selected:
                pool_cards.extend(filter_cards(registry.pools[name], excluded))
            drawn = draw_random(pool_cards, want)
            name_counts = Counter(
                card.name for name in selected for card in registry.pools[name].cards
            )
            if len(selected) == 1:
                result = self._format_single(drawn, selected[0], len(pool_cards))
            else:
                result = self._format_merge(
                    drawn, selected, len(pool_cards), name_counts
                )
        else:
            if counts is not None:
                if not isinstance(counts, (list, tuple)):
                    raise DrawError("counts 必须是整数数组")
                if len(counts) != len(selected):
                    raise DrawError(
                        f"counts 长度（{len(counts)}）必须与 pools 数量"
                        f"（{len(selected)}）一致"
                    )
                per_counts = [parse_count(value) for value in counts]
            else:
                per_counts = [parse_count(count)] * len(selected)
            groups: list[tuple[str, list[Card], int]] = []
            all_drawn: list[Card] = []
            for name, want in zip(selected, per_counts):
                available = filter_cards(registry.pools[name], excluded)
                if want > len(available):
                    raise DrawError(
                        f"牌池 {name} 可抽的牌只有 {len(available)} 张，"
                        f"无法抽 {want} 张"
                    )
                drawn = draw_random(available, want)
                groups.append((name, drawn, len(available)))
                all_drawn.extend(drawn)
            drawn = all_drawn
            result = self._format_separate(groups)

        if temp_entries:
            result += "\n本次临时排除：" + "、".join(temp_entries)
        if temp_warnings:
            result += "\n提示：" + "；".join(temp_warnings[:5])
        result += await self._send_drawn_images(event, drawn, want_image, selected)
        return result

    @register.tool("draw_cards", TOOL_DESCRIPTION, TOOL_PARAMS)
    async def draw_cards_tool(
        self,
        event=None,
        action: str = "draw",
        pool: str | None = None,
        pools: list[str] | None = None,
        count: int = 1,
        counts: list[int] | None = None,
        mode: str | None = None,
        cards: str | None = None,
        exclude: list[str] | None = None,
        send_image: bool = True,
        range: str = "all",
        **kwargs: Any,
    ):
        if kwargs:
            logger.debug("draw_cards ignored unknown args: %s", list(kwargs))
        prefix = "抽牌失败"
        try:
            if action is None:
                action = "draw"
            if not isinstance(action, str):
                raise DrawError("action 必须是 draw 或 list")
            action_text = action.strip().lower() or "draw"
            if action_text not in ("draw", "list"):
                raise DrawError("action 只能是 draw 或 list")
            if action_text == "list":
                prefix = "查询失败"
            self._refresh_from_file()
            registry = self._get_registry(logger.warning)
            if action_text == "list":
                return self._handle_list(registry, pool, range)
            return await self._handle_draw(
                event,
                registry,
                pool=pool,
                pools=pools,
                count=count,
                counts=counts,
                mode=mode,
                cards=cards,
                exclude=exclude,
                send_image=send_image,
            )
        except DrawError as exc:
            message = str(exc).rstrip("。.！!？? ")
            return f"{prefix}：{message}。"
        except Exception as exc:  # noqa: BLE001 - tool must not raise
            logger.exception("draw_cards failed")
            message = str(exc).rstrip("。.！!？? ")
            return f"{prefix}：{type(exc).__name__}: {message}。"

    @on.llm_request(priority=Priority.MEDIUM)
    async def inject_pool_prompt(self, event, request, tag_set) -> None:
        self._refresh_from_file()
        registry = self._get_registry(warn=None)
        if not registry.pools:
            return
        if not any(name != "poker" for name in registry.pools):
            return
        labels: list[str] = []
        for name in registry.pools:
            if name == "mi_poker":
                labels.append("mi_poker（Minis Shen 专属）")
            elif name == "poker":
                labels.append("poker（内置扑克牌）")
            elif name == "tarot":
                labels.append("tarot（内置百年经典塔罗）")
            else:
                labels.append(name)
        if registry.default_pool:
            default_part = f"默认牌池：{registry.default_pool}。"
        else:
            default_part = "默认牌池不可用，请指定 pool/pools。"
        content = (
            f"[抽牌器] 可用牌池：{'、'.join(labels)}。{default_part}"
            "调用 draw_cards 时用 pool/pools 指定牌池；查看牌池里的卡名和数量用 "
            'draw_cards(action="list", pool="牌池名")。'
            "send_image 默认 true，抽牌图会自动发送到当前会话；若结果提示已发送，不要重复发送。"
        )
        request.system_prompt.append(
            Prompt(
                content,
                name="kira_card_draw",
                source="plugin",
                persist=False,
            )
        )
