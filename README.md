# ReadScreen (Desktop)

框选屏幕上的象棋棋盘，实时识别局面并显示皮卡鱼的最优走法。

## 功能

- 框选任意屏幕区域，实时监测画面变化并留证（截图 + 记录）
- 象棋棋盘自动识别：YOLO 检测棋子 -> 拟合 9x10 网格 -> 输出 FEN
- 接入皮卡鱼引擎，在框选区域上画出最优着法箭头
- 全离线运行

## 运行

```powershell
pip install -r requirements.txt
python main.py
```

或双击 `start.bat`（可用环境变量 `READ_SCREEN_PYTHON` 指定解释器）。

依赖：Python 3.10+、PyQt5、Pillow、numpy、onnxruntime。

## 引擎

皮卡鱼未随仓库分发（体积与授权原因）。程序会在工作区内自动查找：

```
pikafish/皮卡鱼象棋/engines/pikafish/
├─ Pikafish-Windows-x86-64-universal.exe
└─ pikafish.nnue
```

也可用环境变量指定：

```powershell
$env:READ_SCREEN_PIKAFISH = '...\Pikafish-Windows-x86-64-universal.exe'
$env:READ_SCREEN_NNUE     = '...\pikafish.nnue'
```

下载：https://github.com/official-pikafish/Pikafish/releases

找不到引擎时「引擎最优走法」自动禁用，识别与 FEN 输出仍可用。

## 打包

```powershell
.\build_exe.bat
```

产物 `dist/ReadScreenDir/ReadScreen.exe`，需要 PyInstaller。

## 数据

运行时数据（截图、FEN、日志）写在 exe 旁的 `data/`；不可写时回退 `%APPDATA%/ReadScreen/data`。

## 致谢

[Pikafish](https://github.com/official-pikafish/Pikafish) — 中国象棋 UCI 引擎（GPL-3.0）
