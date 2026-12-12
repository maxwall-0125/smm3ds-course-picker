# tools/ · 从 SMMDB 备份自行生成数据与封面（进阶）

普通玩家直接下载 [Releases](../../releases) 的完整数据包即可，**不需要**运行本目录脚本。
本目录面向想从 SMMDB 原始备份自行重建 `选关数据.json` 与封面、或想把自己的关卡库接入选关器的用户。

## 1. 依赖

```bash
pip install pymongo pillow
```

## 2. 输入文件

- `courseData.bson`：SMMDB 备份里的关卡二进制集合，每条文档的 `thumbnailPreview` 字段是 4:3 封面 JPEG。
- `关卡总清单.csv`：关卡元数据与分类清单（UTF-8 with BOM），至少包含列：

  | 列名 | 说明 | 示例 |
  | --- | --- | --- |
  | 关卡ID | 24 位十六进制 `_id` | `597223eaf160681a439da30f` |
  | 难度 | 库内难度目录名 | `01_简单` |
  | 风格 | 风格子目录名 | `SMW` |
  | 主题 | 主题标签 | `城堡` |
  | 序号 | 库内编号 | `1` |
  | 文件名 | `.3ds` 文件名 | `E0001_..._9da30f.3ds` |
  | 标题 / 作者 / 星级 | 展示用元数据 | `Spectacular Speedrun!` / `Julian` / `82` |

> 该 CSV 可由你自己的分类脚本从 `courses.bson`（元数据集合）生成；本仓库不强制规定分类规则。

## 3. 生成封面与选关数据

```bash
python build_catalog.py \
  --csv        "3DS关卡库/关卡总清单.csv" \
  --coursedata "backup-sanitized/admin/courseData.bson" \
  --lib        "3DS关卡库"
```

产物：

- `3DS关卡库/封面/<关卡ID>.jpg`（宽 320、JPEG q70、纯黑空图自动跳过、已存在则跳过）；
- `3DS关卡库/选关器/选关数据.json`（16516 条，字段与前端契约一致）。

常用参数：`--thumb-dir`、`--out-json`、`--thumb-width`、`--quality`、`--black-lum`。

## 4. 把关卡二进制转成 3DS 容器

选关器复制的是 `.3ds` 文件。SMMDB 备份里的关卡是 protobuf 二进制，需要用
[cemu-smm](https://github.com/cemu-project/cemu-smm)（Node.js）的 `deserialize()` + `to3DS()` 转换，
并按 `难度/风格` 分类落盘、清洗 Windows 非法文件名字符。转换属于另一条管线，
可参考 cemu-smm 仓库的 `lib/course.js` / `lib/image.js`，本仓库不捆绑其 `node_modules`。

## 5. 目录约定

选关器服务端会自动探测关卡库根（含 `封面/` 或 `01_简单/…` 的目录），优先级见根目录 `README.md`。
最稳妥的布局仍是：

```
3DS关卡库/
├─ 选关器/  (picker_server.py、选关器.html、选关数据.json、启动选关器.bat)
├─ 封面/
└─ 01_简单/ … 05_未评级/
```

## 6. 版权

脚本只处理你合法持有的备份数据。关卡与封面版权归任天堂及原作者所有，请勿公开再分发关卡本体。
