"""使用与工作台相同的场景入口。"""
from argparse import ArgumentParser
from json import dumps
from sys import stdout

from .presentation import export_run
from .scenarios import UnknownScenario, choices
from .workflow import replay


def main(argv=None):
    parser = ArgumentParser(description='生鲜缺货替代推荐')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('scenarios', help='列出随工程附带的回放场景')
    execute = commands.add_parser('replay', help='执行场景并生成业务结果')
    execute.add_argument('scenario')
    execute.add_argument('--format', choices=('json', 'csv'), default='json')
    args = parser.parse_args(argv)
    if args.action == 'scenarios':
        print(dumps(choices(), ensure_ascii=False, indent=2))
        return 0
    try:
        result = replay(args.scenario)
    except UnknownScenario:
        parser.error('找不到场景 ' + args.scenario)
    if args.format == 'csv':
        stdout.write(export_run(result))
    else:
        print(dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
