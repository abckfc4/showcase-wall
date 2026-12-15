# Showcase Wall · 作品墙

**把 GitHub 仓库做成一扇门面。** 输入一个 GitHub 用户名，生成一面可部署到 GitHub Pages 的作品墙；输入一个 `OWNER/REPO`，生成一张 README 横幅、一个贴进 README 的展示区和一页项目展板。

纯静态站点，零前端依赖，生成器只使用 Python 标准库。

![Showcase Wall 预览](preview.png)

## 三种用法

### 1) 任意 GitHub 用户 → 自动作品墙

```powershell
python build.py --user octocat --out dist-octocat --open
```

- 自动拉取该用户的公开仓库（最多 100 个，跳过 fork / archived）；
- 自动生成分类、卡片、标签、stars/forks、语言、许可证和最近更新时间；
- 输出 `dist-octocat/index.html`、`data.json`；
- 适合部署成 `https://<username>.github.io/` 或 GitHub Pages 项目页。

直连 GitHub：

```powershell
python build.py --user octocat --out dist-octocat --proxy "" --open
```

走代理：

```powershell
python build.py --user octocat --out dist-octocat --proxy http://127.0.0.1:7890
```

### 2) 团队/个人精选作品墙

不带 `--user` 时读取 `showcase.json` 里的精选作品，也就是这份仓库默认展示的页面：

```powershell
python build.py --open
```

- 可手工维护 `projects`（标题、文案、封面、详情、标签、命令、链接）；
- 自动合并 GitHub 上还没写进 `projects` 的公开仓库；
- 也扫描本地 git 仓库（`build.scan_roots`），读取 `package.json` 版本；
- 产物在 `dist/index.html`、`dist/data.json`、`dist/assets/*`。

### 3) 单个 GitHub 仓库 → README 门面

在**目标仓库的根目录**里运行（`<showcase>` 是这份 Showcase Wall 的目录）：

```powershell
python <showcase>\build.py --repo abckfc4/dsh-think-loop-guard --out docs/showcase --apply-readme README.md
```

产出（相对当前目录，也就是目标仓库根目录）：

- `docs/showcase/banner.svg` — 1280×360 的自包含 SVG 横幅，可放进 README；
- `docs/showcase/README_SECTION.md` — 带横幅、徽章、指标表和 clone 命令的 README 区块；
- `docs/showcase/index.html` — 只展示这一个仓库的小展板；
- `README.md` 顶部自动插入展示区（重复运行会替换同一区块，不会叠加），首次修改会留下 `README.md.bak`。

不加 `--apply-readme` 时只生成素材，不改任何 README。默认横幅路径是 `docs/showcase/banner.svg`，可用 `--asset-path` 改成别的相对路径。

示例素材在 [`examples/dsh-think-loop-guard/`](examples/dsh-think-loop-guard/)。

## GitHub Pages 自动部署

仓库已经带好 [`.github/workflows/pages.yml`](.github/workflows/pages.yml)。

1. 推到 GitHub，仓库设置里 `Pages → Build and deployment → Source` 选 **GitHub Actions**；
2. 之后每次 push 到 `main`、每 6 小时定时任务、手动 `workflow_dispatch` 都会重建并发布；
3. 默认按 `showcase.json` 生成。想让它展示某个 GitHub 用户的全部公开仓库，在仓库的 `Settings → Secrets and variables → Actions → Variables` 加一个变量 `SHOWCASE_USER=<login>` 即可。

工作流会设置 `GITHUB_TOKEN` 提高限流额度；本地运行想少碰未认证限额，也可以设置 `GITHUB_TOKEN`。

## 常用参数

| 参数 | 作用 |
| --- | --- |
| `--user LOGIN` | 自动生成某 GitHub 用户的公开仓库作品墙（忽略 `projects` 与本地扫描） |
| `--repo OWNER/NAME` | 生成单仓库横幅/README 区块/小展板 |
| `--out DIR` | 输出目录，默认 `dist/`（`--repo` 模式默认 `repo-showcase/<name>/`） |
| `--offline` | 不联网，用 `cache/` 缓存 |
| `--proxy URL` | 指定 HTTP(S) 代理；`--proxy ""` 强制直连 |
| `--open` | 构建完打开浏览器 |
| `--no-local` | 精选模式跳过本地仓库扫描 |
| `--asset-path PATH` | 单仓库 README 区块里横幅的相对路径 |
| `--apply-readme PATH` | 把展示区块写入指定 README，并保留 `.bak` |

本地快速预览：

```powershell
python -m http.server 8765 -d dist
# http://127.0.0.1:8765/
```

## 配置文件

`showcase.json`：

```json
{
  "site": {
    "name": "作品墙",
    "eyebrow": "WORKS · 2026",
    "heading": "把做过的，摆出来。",
    "intro": "……",
    "owner": "董奥奇",
    "github_user": "abckfc4",
    "repo": "abckfc4/showcase-wall"
  },
  "build": {
    "out": "dist",
    "cache": "cache/github.json",
    "scan_roots": ["../oss"],
    "scan_depth": 4,
    "include_all_github": true,
    "include_forks": false,
    "include_archived": false,
    "proxy": "http://127.0.0.1:7890"
  },
  "projects": []
}
```

单个作品支持的字段：`title / subtitle / category / accent / cover / status / tags / summary / description / highlights / stats / repo / local_path / command / links / gallery`。`cover` 可以是 `repo`、`loop`、`memory`、`chat`、`wave`、`cake`、`report`，也可以是 `assets/xxx.webp`。

## 文件

- `build.py` — 构建器：自动仓库墙 / 精选墙 / 单仓库展示
- `repoface.py` — 横幅 SVG 与 README 区块生成
- `template.html` — 页面模板（HTML / CSS / JS 全部内嵌）
- `showcase.json` — 站点文案、构建配置、精选作品
- `assets/` — 精选作品图
- `examples/` — 单仓库生成的演示素材
- `dist/` — 默认构建产物
- `preview.png` — 页面预览
- `cache/` — GitHub 元信息缓存

## License

MIT
