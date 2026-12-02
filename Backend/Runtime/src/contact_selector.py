"""Local checkbox window; reads contact metadata only and never sends messages."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from selected_contacts import ContactSelection, SelectionError, valid_id


def catalog(rows, account_id, *, selected_only=False):
    from bot_adapter import _contact_name_keys, _unique_contact_name
    from draft_data import _personal_contact
    owners, result = {}, {}
    for row in rows:
        for name in [row.get("name"), *row.get("aliases", [])]:
            for key in _contact_name_keys(name):
                owners.setdefault(key, set()).add(row.get("talker"))
    for row in rows:
        talker, name = row.get("talker"), row.get("name")
        if (not valid_id(talker) or talker == account_id or not name
                or not _personal_contact(row) or row.get("_not_personal")):
            continue
        status = ("" if selected_only else
                  "免打扰，暂不发送" if row.get("isMuted") is True else
                  "免打扰状态未知，暂不发送" if row.get("isMuted") is not False else
                  "重名，暂不发送" if not _unique_contact_name(owners, name, talker) else "")
        result[talker] = {"talker": talker, "name": name, "status": status}
    return sorted(result.values(), key=lambda row: (row["name"].casefold(), row["talker"]))


def choose_contacts(selection, rows_provider, account_id, *, v31=False):
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.title("微信机器人 V31 分条版 · 自动回复联系人" if v31 else "微信机器人 · 自动回复联系人")
    root.geometry("650x690")
    root.minsize(480, 420)
    saved = False
    variables, rows = {}, []
    try:
        selected = selection.selected()
    except SelectionError:
        selected = frozenset()
    ttk.Label(root, text="只自动回复勾选的个人私聊", font=("Helvetica", 18, "bold")).pack(
        anchor="w", padx=18, pady=(18, 8))
    ttk.Label(root, text="保存后立即生效 · 未勾选不扫描 · 免打扰和群聊不回复").pack(anchor="w", padx=18)
    note = "V31 分条版名单保存在本机独立配置中。" if v31 else "名单仅保存在本机，联系人卡继续按人独立参考。"
    ttk.Label(root, text="发送从微信左侧会话栏进入；将常聊的人置顶，可减少滚动。\n" + note).pack(anchor="w", padx=18, pady=8)
    filter_text = tk.StringVar()
    ttk.Label(root, text="筛选这个名单（不会在微信搜索）").pack(anchor="w", padx=18)
    ttk.Entry(root, textvariable=filter_text).pack(fill="x", padx=18, pady=(4, 8))
    frame = ttk.Frame(root)
    frame.pack(fill="both", expand=True, padx=18)
    canvas = tk.Canvas(frame, highlightthickness=0)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    inner = ttk.Frame(canvas)
    embedded = canvas.create_window((0, 0), window=inner, anchor="nw")
    inner.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda event: canvas.itemconfigure(embedded, width=event.width))
    canvas.bind_all("<MouseWheel>", lambda event: canvas.yview_scroll(-int(event.delta), "units"))
    count = tk.StringVar()

    def update_count(*_):
        count.set(f"已勾选 {sum(v.get() for v in variables.values())} 人；只处理保存之后的新消息")

    def render(*_):
        for child in inner.winfo_children():
            child.destroy()
        query = filter_text.get().strip().casefold()
        for row in rows:
            talker, name = row["talker"], row["name"]
            if query and query not in name.casefold():
                continue
            text = name + ("  ·  " + row["status"] if row["status"] else "")
            ttk.Checkbutton(inner, text=text, variable=variables[talker], command=update_count).pack(
                anchor="w", fill="x", pady=5)
        update_count()

    def refresh():
        nonlocal rows
        try:
            rows = catalog(rows_provider(), account_id)
        except Exception:
            messagebox.showerror("未刷新", "联系人读取失败，请保持独立读取已连接后重试。", parent=root)
            return
        live = {row["talker"] for row in rows}
        for talker in set(variables) - live:
            del variables[talker]
        for row in rows:
            variables.setdefault(row["talker"], tk.BooleanVar(value=row["talker"] in selected))
        render()

    def save():
        nonlocal saved
        try:
            selection.save(talker for talker, variable in variables.items() if variable.get())
        except (OSError, SelectionError):
            messagebox.showerror("未保存", "名单没有保存，请检查本机数据目录权限后重试。", parent=root)
            return
        saved = True
        root.destroy()

    ttk.Label(root, textvariable=count).pack(anchor="w", padx=18, pady=8)
    buttons = ttk.Frame(root)
    buttons.pack(fill="x", padx=18, pady=(0, 18))
    ttk.Button(buttons, text="刷新联系人", command=refresh).pack(side="left")
    ttk.Button(buttons, text="全部取消", command=lambda: ([v.set(False) for v in variables.values()], render())).pack(side="left", padx=8)
    ttk.Button(buttons, text="保存名单", command=save).pack(side="right")
    filter_text.trace_add("write", render)
    refresh()
    root.lift()
    root.mainloop()
    return saved


def main(*, v31=False):
    print('请在智了·独立实验版的联系人页面修改名单。该页面核对原生身份，勾选的个人私聊全部回复。')
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='选择 V31 分条版自动回复的联系人')
    parser.add_argument('--v31', action='store_true', required=True, help='编辑 V31 分条版的独立名单')
    raise SystemExit(main(v31=parser.parse_args().v31))
