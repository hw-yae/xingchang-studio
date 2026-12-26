# 本地协作与交付

所有命令从工作台根目录执行。下文的 `idea`、`source` 和 `detail` 仅为占位项目编号。项目编号由小写字母、数字、短横线和下划线组成，首字符需为字母或数字。网页会自动生成编号。

## 查找和启动

```powershell
python -X utf8 studio.py doctor
python -X utf8 studio.py serve
```

默认本机地址为 `http://127.0.0.1:8766/`。服务占用当前终端，另开终端操作 CLI。项目目录在首次使用时自动创建。

```powershell
python -X utf8 studio.py new idea --name "新设计" --message "一句话任务"
python -X utf8 studio.py new source --name "已有资料" --existing
python -X utf8 studio.py status idea
python -X utf8 studio.py inbox
```

## 按版本协作

每次编辑前执行 `status 项目编号`，使用当次输出的 rev。下列 `当前版本`、路径和记录序号需要逐次替换。`edit` 接收某一节点完整的 UTF-8 JSON。读取 `projects/编号/project.json` 的现有结构，保留不相关字段。暂存文件另建子目录，不覆盖原始资料。

```powershell
python -X utf8 studio.py edit idea --stage brief --file .work/brief.json --rev 当前版本 --message "补充使用场景"
python -X utf8 studio.py import idea --stage reference --file .work/参考.png --rev 当前版本
python -X utf8 studio.py recipe idea --file .work/shape.json --rev 当前版本
python -X utf8 studio.py bind source --file .work/核查后.blend --rev 当前版本
python -X utf8 studio.py newtake idea --stage model --rev 当前版本 --message "保留旧版，另作结构演示"
python -X utf8 studio.py note idea --stage shots --rev 当前版本 --message "说明实际改动和未完成项"
python -X utf8 studio.py done idea --index 2 --rev 当前版本 --message "回复对应的修改单"
python -X utf8 studio.py review idea --stage motion --rev 当前版本 --message "复核过的镜头与结果"
```

- `done` 的 index 取自 `inbox`，完成后只回复对应请求。`review` 从指定节点起标记后续复核状况，只在确实检查过时使用。二者均不代表本人确认。
- rev 冲突时重新读取数据和修改记录，合并保存。恢复由用户在界面发起。修改文字、改模型和重新核查应分别留下真实记录。
- 外部材料仅作参考。上传限制 128 MB。已核对的自包含 `.blend` 可直接登记。资料清单中的相对引用应在换工作区后重新核对。

## 节点格式

空结构和类型见 `studio.py` 的 `blank` 与 `validate_structure`。提交的节点字段需完整。列表中的编号在本列表内唯一，使用字母、数字、下划线和短横线。引用多个编号时用逗号分隔。

| 节点 | 字段 |
| --- | --- |
| brief | name、mode、goal、audience、scenario、promise、width、height、fps、seconds |
| research | 条目数组。id、title、url、date、fact、interpretation |
| definition | position、choice、limits、checks。每条检查有 id、what、evidence、parts、test |
| reference | 条目数组。id、title、url、seen、use、rights |
| model | notes、parts。每个部件有 id、label、spec、color |
| shots | 条目数组。id、name、view、action、shows、camera、frames、key |
| motion | notes、parameter、amount |
| delivery | notes、review |

`mode` 为“从想法开始”或“从已有资料开始”。width、height 为偶数，fps 为 1 到 120 的整数，seconds 不超过 600。颜色写成 `#RRGGBB`。evidence 指向调研，创意假设可留空并说明。parts 指向部件。shows 指向需求，所有需求均应在分镜中出现。每镜的 key 在 1 到 frames 之间。镜头总帧数等于 fps 乘以 seconds。

## 处理画面标注

inbox 返回的 pin 内，take 为整机版本目录，study 表示是否进入 study 子目录。medium 是 film、preview、board、clay 或 assembly。拆解的镜号为 D01，study 为 false，文件对应 layers/assembly.mp4。frame 为从 1 起算的全片帧号，shot 为已核对的镜头号。x、y 为从左上角起算的百分比。先核对是否指向历史版本。用户若定位旧镜头，确认要改的差异需要如何应用到当前版本。

- 图片在对应目录下，文件名为六位帧号加 .png。视频可按零起算的 frame - 1 抽取精确一帧供核对。预演有重复采样帧，不能从预演推断最终运动是否流畅。
- 例如在当前目录用 `ffmpeg -v error -i 路径/film.mp4 -vf "select=eq(n\,32)" -frames:v 1 .work/frame33.png` 提取第 33 帧。检查是否覆盖已有文件。位置用于理解修改对象，勿直接涂改成片来代替三维修改。
- 回复时记录执行过的调整、未变项、所查帧号和新版本，以便在协作页回看。

## 两种建模方式

### 已核查的 Blender 场景

- 旧项目和复杂新模型都可走 `bind`。只操作副本，核对单位、原点、版本、外部库、贴图和字体。将链接库本地化并打包外部依赖。STEP 上传只作归档。必要时另行进行格式转换。
- 每个部件用同名集合或同名父对象组织。各部件的可见产品几何应互不重叠归属。灯光、布景和摄影机单列。分镜相机名称与工程一致，通过时间轴相机标记切换。帧从 1 开始，结束于总帧数，输出百分比 100。推荐 Cycles。关闭外写的合成节点。使用可信和已核对的工程，禁用自动执行不等同于安全沙箱。
- 可选细节机位从 `Detail.01` 开始连续编号，最多 32 个。自定义属性 `sample_frame` 为全局帧号，默认 1。`label` 为显示名。成片阶段按需输出 2304 × 1296 细节图。
- 参数变动需要按实际情况更新 Blender 工程并重新登记。尤其要核对颜色、动作、时间轴和相机。后台采用 `--factory-startup --disable-autoexec`。仅在需要协作编辑时考虑本地已配置的 Blender MCP。

### 参数化 JSON 模型

需要快速做可调色、可调节奏的实体构型时使用 `recipe`。只读取声明数据。先完成部件表和分镜表，编号对应后再登记。完整字段校验见 [model_recipe.py](../scripts/model_recipe.py)。

- 顶层 `parts` 是以部件编号为键的对象。每个部件包含 `shapes` 数组。可设 `origin` 作为旋转中心和相对位置，`metal` 与 `rough` 为 0 至 1，`grain` 表示加入细纹。
- 形体支持 `box` 加 size 三分量，`cylinder` 加 radius 与 depth，`sphere` 加 radius，`ring` 加 radius 与 tube，`tube` 加 points 和 radius，`loft` 加由宽、深、高度、圆角半径组成的 rows，`text` 加 text 和 size。`at` 是相对部件原点的三坐标，`rotate` 是 XYZ 角度。可单独指定 color、metal、rough、grain。box 和 cylinder 可设 bevel。
- 部件可设 `keys` 数组。每个元素包含从 0 到 1 严格递增的 t，可选 move 三分量和 rotate 三个角度。时间映射至整段动画，位移和角度乘以 motion.amount。建议写明首尾状态。
- `cameras` 以每镜独立相机名为键，每台相机写 from 和 target 三坐标。选填 to、endTarget、lens 毫米值和 aperture 光圈值。`details` 数组为额外静帧机位，可用 t 选择采样时间并以 label 命名。相机、部件和内置布景使用不同名称。
- 顶层还可填 floor 地面色、span 灯光布局尺度、power 亮度倍数、scale 单位比例。地面位于 Z 为 0 的平面。高精度曲面、复杂约束与专有机构建议单独制作可编辑 Blender 工程。

## 输出、验证和交付

```powershell
python -X utf8 studio.py render idea --until geometry
python -X utf8 studio.py render idea --until views
python -X utf8 studio.py render idea --until clay
python -X utf8 studio.py render idea --until board
python -X utf8 studio.py render idea --until preview
python -X utf8 studio.py render idea --until film
python -X utf8 skills/product-film/scripts/handoff.py idea
```

geometry 验证部件、机位、帧段、尺寸和依赖，导出 3D 视图。views 单独生成正、侧、俯投影。film 会依次补齐白模、分镜、预演、成片和相应的检查。查看 `projects/编号/renders/版本/` 内的 source.blend、scene.json、inspect.json、film-check.json。抽查镜头起止、转场、材质、运动轨迹与遮挡。简化材质、抽样变换和视频技术信息不能证明物理正确性。新版本按参数生成，日志和可续渲的帧在 `.work/`。在修改后重新导出手册。

## 可选扩展

```powershell
python -X utf8 skills/product-film/scripts/mechanism.py idea detail --hero 12
python -X utf8 skills/product-film/scripts/assembly.py idea --quality proof
python -X utf8 skills/product-film/scripts/assembly.py idea --quality film
python -X utf8 skills/product-film/scripts/handoff.py idea
python -X utf8 skills/product-film/scripts/showcase.py idea source --proof
python -X utf8 skills/product-film/scripts/showcase.py idea source
```

- 独立机构用另一个项目制作，单独准备部件、分镜和场景。整机已完成 geometry 后可挂接。`--hero` 是机构时间线里的海报帧，省略时用首镜分镜帧。保留两个项目，记录示意尺度和验证范围。
- 拆解默认冻结整机第 1 帧，将各部件按列表顺序向上分离。`proof` 检查试拍图，`still` 加出高清静帧，`film` 导出 96 帧、24 fps、1440 × 1080 的拆解片、可交互 3D 数据和两张 4K 图。检查结果通过后才会挂到当前版本。
- 自定义拆解可附加 `--config 文件.json`。groups 是数组，每组填 name、parts 编号数组和可选的 offset 位移三分量。每个部件只分到一组。顶层可设 frame 基础帧，angles 四个角度依次为起止方位角、起止仰角，detail 是从 0 开始的特写组序号，notes 为说明。试拍与正式渲染使用同一配置。已有正式拆解或机构版本时，先用 newtake 另建版本再生成新方案。
- 合集从左到右按项目编号剪辑。只读取当前已完成的成片和可用的结构演示，存在拆解时再生成完整版。Blender VSE 工程、影片和章节索引写入 `deliveries/showcase/`，输出为 1920 × 1080、24 fps。项目源片路径相对保存，移动时保持目录关系。
