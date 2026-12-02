"""Legacy diagnostic entry disabled in the isolated R8 product."""
import argparse


def main():
    parser = argparse.ArgumentParser(description="独立实验版的发送校验由应用启动流程统一核对。")
    parser.parse_args()
    print("请从智了·独立实验版点击启动。独立诊断入口不会创建发送器或操作微信。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
