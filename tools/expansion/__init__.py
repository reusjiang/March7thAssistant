"""电脑版模拟宇宙扩展任务。保留局内进度，始终以游戏内奖励记录为准。"""


def run(mode, session):
    from module.accounts.runtime import verify_ready
    from module.config import cfg
    from module.logger import log
    from tasks import game
    from tasks.base.universe_expansion import ExpansionSelectionError
    from utils.paths import data_dir
    from pathlib import Path

    from .actions import Intervention, start_timer
    from .flow import explore
    from .goals import Ledger

    try:
        uid = getattr(cfg, "bound_account", None)
        if not uid or uid != (session.record.get("account") or {}).get("uid"):
            raise Intervention("请在小助手中添加当前账号，使用 --account 指定已登录的账号。")
        game.start(screen_ready=lambda: True, optimize_graphics=False)
        verify_ready(cfg)
        ledger = Ledger(Path(data_dir()) / "expansion", uid, mode)
        start_timer(90 * 60, ledger)
        return explore(mode, ledger)
    except (Intervention, ExpansionSelectionError) as exc:
        from utils.screenshot_util import save_error_screenshot
        log.warning(str(exc))
        save_error_screenshot(log, error=str(exc))
        session.note(error=str(exc), reason="expansion_review")
        return False
