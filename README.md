# 屏间观测 READ SCREEN

框选屏幕上的任意一块区域，实时查看它，并在画面出现明显变化时自动记录（含截图）。
框选区域会保留一个始终置顶的细边框；边框一侧有灵敏度浮层，可以边看实时变化边调阈值。
如果框的是象棋棋盘，程序会用 YOLO 自动识别棋子、拟合 9×10 网格，把当前局面的 FEN 写到文件，
再接皮卡鱼引擎在框选区域上画出最优走法。
原生桌面程序（PyQt5 + onnxruntime + 本地 UCI 引擎），不依赖浏览器，不联网。

## 运行

双击 `start.bat`，或在项目目录执行：

```powershell
& D:\anaconda\envs\labelme\python.exe main.py
```

`labelme` 环境自带 PyQt5 5.15.2 / Pillow / numpy / onnxruntime；`bge_train` 没有 PyQt5，别用它。
棋盘识别走 ONNX（不装 torch），模型在 `models/board_yolo.onnx`（约 12 MB，随项目提供）。

如果双击没反应，用 `python.exe` 在终端里启动，错误会直接打出来。

## 安装包

已提供 `installer.iss`（Inno Setup 脚本）。它会先生成 onedir 版，再把程序、
识别模型、皮卡鱼引擎和 NNUE 一起打成一个安装程序：

```powershell
# 1) 生成 onedir 产物
& D:\anaconda\envs\labelme\python.exe -m PyInstaller --noconfirm --clean read_screen_onedir.spec

# 2) 把引擎放进产物目录（安装包会一并打包）
Copy-Item <pikafish>\*.exe,<pikafish>\*.nnue dist\ReadScreenDir\pikafish\

# 3) 编译安装包
& 'C:\Users\<you>\AppData\Local\Programs\Inno Setup 6\ISCC.exe' installer.iss
```

产物：`dist\ReadScreen-Setup-<版本>.exe`（约 110 MB，免管理员权限安装）。

## 打包成 exe

已提供 `read_screen.spec` / `read_screen_onedir.spec` 和 `build_exe.bat`（需要 PyInstaller）：

```powershell
cd E:\linux\project\read_screen
.\build_exe.bat
# 目录版（推荐）
& D:\anaconda\envs\labelme\python.exe -m PyInstaller --noconfirm --clean read_screen_onedir.spec
# 单文件版
& D:\anaconda\envs\labelme\python.exe -m PyInstaller --noconfirm --clean read_screen.spec
```

产物：

- **推荐**：`dist\ReadScreenDir\` 目录版（启动约 2 秒）
- `dist\ReadScreen.exe` 单文件版（约 88 MB）：启动约 5 秒，
  PyInstaller 会二次拉起自身，**可能每次启动都触发 SmartScreen**，只作备用。

单文件版说明：

- 棋盘模型已经打进去；启动时把依赖解压到**当前工作目录**的 `_MEIxxxx`，退出自动删除
  （用 `runtime_tmpdir="."` 避开 C 盘临时空间不足；请从资源管理器双击，或先 cd 到 exe 所在目录再运行）。
- 没有代码签名，首次运行 Windows SmartScreen 会提示“已保护你的电脑”：
  点「更多信息」→「仍要运行」即可，这是未签名 exe 的正常提示。
- 运行数据（events / fen / session / app.log）写在 exe 旁的 `data\`；如果目录不可写，自动退到 `%APPDATA%\ReadScreen\data`；
- **皮卡鱼引擎不打进 exe**（体积大且有 GPL 授权），仍按下面「皮卡鱼引擎」一节查找：
  exe 所在目录及向上几层的 `pikafish\皮卡鱼象棋\engines\pikafish`，或用 `READ_SCREEN_PIKAFISH` / `READ_SCREEN_NNUE` 指定。
  所以把 exe 放在项目里可以直接用引擎；拷到别处时要把 `pikafish` 目录一起放过去或设环境变量。

重新打目录版（启动快、不会反复弹 SmartScreen）：

```powershell
& D:\anaconda\envs\labelme\python.exe -m PyInstaller --noconfirm --clean read_screen_onedir.spec
```

自检（不弹界面，直接跑识别 + 引擎，把结果写 JSON）：

```powershell
Start-Process .\dist\ReadScreenDir\ReadScreen.exe -Wait -ArgumentList @(
  '--diagnose', 'E:\linux\.dsh-tmp\raw_841.png', '--out', 'E:\linux\.dsh-tmp\diag_exe.json')
```

出问题先看 `data\app.log`。

打包时踩到并已修好的坑（换环境重新打包时会再遇到）：

- conda 环境的 `_ctypes`/`pyexpat` 依赖 `Library\bin` 里的 `ffi.dll`、`libexpat.dll` 等，
  PyInstaller 默认不收集 → spec 里显式加入；
- PyInstaller 会混用不同来源的 `MSVCP140`/`MSVCP140_1`（14.51 与 14.44），
  导致 onnxruntime 报“DLL 初始化例程失败” → spec 里统一用 System32 的同一套 VC 运行库；
- 附加了 `runtime_hook_dll.py`，把 `_MEIPASS` 和 `onnxruntime\capi` 加进 DLL 搜索路径。

## 用法

1. 点「框选屏幕区域」，在整屏截图上拖出矩形，回车或点「确认并开始监测」。
2. 程序立即开始采样（每秒 10 帧），预览区显示这块屏幕的实时画面。
3. 框选区域外侧会出现：
   - **监测边框**：始终置顶、鼠标穿透，不影响你操作被监测的窗口；监测中为深赤陶色，暂停后变为浅色。
   - **浮动面板**：在区域右侧（右侧放不下时自动换到左侧 / 下方 / 上方）。拖动标题或卡片空白处可移动位置，
     面板上可以直接：
     - 拖动滑杆调灵敏度阈值
     - 点「红方 / 黑方」切换当前轮到哪一方走（与主界面的下拉框双向同步）
     - 勾选「显示推荐走法」开关箭头与引擎计算
     面板底部实时显示这块区域的「当前变化」。
4. 主窗口的「保存检测画面（生成截图）」默认勾选；取消后仍会记录变化的时间和峰值，但不写截图文件。
5. 变化面积超过阈值时开始记录；画面安静 1.2 秒后收尾，生成一条记录。
6. 点记录打开当时的截图；未保存画面时记录上会标注「无截图」。「清空」按两次确认，会同时删除截图文件。

区域、灵敏度、是否保存画面、是否在监测都会写进 `data/session.json`，下次启动自动恢复（连同边框和浮层）。

## 棋盘识别与 FEN

框选的范围把**整块棋盘**包进来即可，不用卡着边线。程序会自动做三件事：

1. 用 YOLO 检测 14 类棋子（红黑各 7 类），丢掉尺寸异常的误检；
2. 用棋子中心自动拟合 9 列 × 10 行的网格，并搜索行/列偏移，让双方将帅落在九宫内；
3. 根据红帅在上还是在下自动判断画面朝向，输出标准 FEN。

- 默认开启**实时识别**：监测期间每 0.7 秒取最近一帧识别一次（CPU 约 0.1–0.3 秒/次，不占 GPU），
  走子后 FEN 文件通常在 1 秒内更新。
- 也可以关掉「实时识别」，保留「变化后识别」（画面稳定后识别一次），或随时点「识别棋盘」手动识别。
- 识别结果写到 `data/fen/current.fen`；内容没变时不重复写，历史追加到 `data/fen/history.jsonl`。
- 面板里可以复制 FEN、打开 FEN 目录；「轮到」选择器决定 FEN 的走子方字段（单张画面看不出轮到谁）。
- 前后两个局面会用象棋规则验证是不是一步合法走子，能验证时自动推断并切换「轮到」。
- 状态行会显示识别到的棋子数、平均置信度和耗时。红方在下、黑方在下两种朝向都支持。

FEN 文件示例：

```
2bakab2/4n4/1c2c1n2/p1R1p1p1p/2p6/6P2/P1P1P2rP/1CN1CrN2/6R2/2BAKAB2 b - - 0 1
```

模型来源与重新导出见 `models/README.md`。

## 皮卡鱼引擎（最优走法）

默认引擎路径：

```
E:\linux\project\pikafish\皮卡鱼象棋\engines\pikafish\
├─ Pikafish-Windows-x86-64-universal.exe
└─ pikafish.nnue
```

程序会在工作区里自动查找；也可以用环境变量 `READ_SCREEN_PIKAFISH` / `READ_SCREEN_NNUE` 指定。
找不到引擎时「引擎最优走法」会自动禁用。

- 每识别出一个**新**局面就送引擎分析一次（默认思考 1 秒，可选 0.5 / 2 秒），相同 FEN 不会重复分析。
- 面板显示着法、红优/黑优（已换算成红方视角）、搜索深度和耗时。
- 同时会在框选区域上画一支箭头和「着法 + 评分」小标签，鼠标穿透，不影响操作。
- 引擎进程常驻，分析在后台线程；窗口关闭时会自动退出。

> 浮层与箭头调用了 Windows 的 `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`：
> 它们不会进入本程序的屏幕截图和棋盘识别（否则箭头会被当成棋子），也不会出现在外部录屏里。
> 这是为了避免“识别→画箭头→箭头又被识别”的反馈。

## 判定规则

| 项 | 值 |
| --- | --- |
| 采样帧率 | 10 帧/秒（固定） |
| 单像素变化阈值 | 灰度差 > 18 |
| 触发阈值 | 变化像素占比 ≥ 灵敏度（0.2%–20%，默认 1.0%） |
| 事件合并 | 安静 1.2 秒后结束 |
| 最短记录 | 0.6 秒 |
| 记录上限 | 最近 200 条，超出自动删除最旧的截图 |
| 画面保存 | 默认开启，可随时取消；关闭后只记录时间与峰值 |

## 文件

```
main.py          主窗口与交互
monitor.py       采集线程、帧差、事件记录
selection.py     整屏框选层
overlay.py       区域边框与浮动灵敏度面板
board_reader.py  YOLO(ONNX) 棋子检测 + 网格拟合 + FEN
fen_service.py   FEN 落盘与后台识别线程
engine_service.py 皮卡鱼 UCI 封装、走子方推断、引擎线程
xiangqi_rules.py 象棋走法规则（合法局面 / 走子方推断）
ui.py            主题与控件
models/board_yolo.onnx  棋盘识别模型
data/events/     开启保存时的截图与缩略图（自动生成）
data/events.jsonl 记录索引（自动生成）
data/fen/current.fen   当前局面的 FEN（自动生成）
data/fen/history.jsonl FEN 历史（自动生成）
data/session.json 区域、灵敏度、FEN 选项的记忆（自动生成）
```

## 限制

- 只支持同时监测一个区域；换区域会重新开始。
- 棋盘识别依赖完整画面：棋子被手/弹窗挡住、棋盘只露出一部分、或者画面缩放过大，都可能识别失败；失败时状态行会给出原因，不会写坏 `current.fen`。
- 一张静态画面无法判断轮到谁走：初始按「轮到」下拉框（默认红方）；出现第一次合法走子后会自动推断并切换。
- 引擎只分析合法局面；识别结果不合法时不会发送给引擎，避免引擎进程退出。
- 灵敏度浮层是置顶窗口，会盖住它下面的内容；不需要时可以把面板拖到其他角落。
- 锁屏、远程桌面断开、显示器分辨率切换时可能采不到画面，连续失败会自动停止并在界面上提示。
- 多显示器按整个虚拟桌面框选，坐标会正确换算。
- 为保证金坐标一致，程序关闭了 Qt 的高 DPI 缩放；在 125% 缩放下界面会偏小，但框选与监测坐标仍准确。
- 画面和记录全部留在本机，不做任何上传。
- 关闭主窗口会立即撤掉边框/灵敏度面板/箭头并退出程序；如果上次退出时正在监测，下次启动仍会自动恢复。