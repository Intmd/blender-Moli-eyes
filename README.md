# Moli · 果冻眼 | Blender Jelly Eyes

[![Blender](https://img.shields.io/badge/Blender-5.3-orange)](https://www.blender.org/)
[![Version](https://img.shields.io/badge/version-2.0.0-green)](CHANGELOG.md)
[![License](https://img.shields.io/badge/license-GPL--3.0--only-blue)](LICENSE)

在 Blender 里选中虹膜材质，点击一次绑定，让虹膜、瞳心和眼神光各自带一点惯性。转眼时高光稍晚跟上，睁眼时瞳心轻轻回弹。适合 MMD 和其他有独立虹膜材质的角色。

![果冻眼近景预览](docs/preview.jpg)

![移视、眨眼与光照演示](docs/demo.gif)

> 自 2.0.0 起统一以 **Moli** 命名：插件显示名、模块目录（`moli_eyes`）、发布包（`Moli_Eyes_2.0.zip`）、操作器与节点组均为 Moli。升级 1.0 旧工程时仍会识别原有的「澄光」向量材质节点并原地升级。

## 特性

- **按材质绑定**：选中虹膜材质即可绑定，按材质占用的网格区域自动测量双眼，不依赖特定骨架或命名。
- **分层惯性**：虹膜、瞳心、眼神光各自跟随，转动视线时高光稍晚到位；也可单独调节高光惯性。
- **待机微动**：不导入任何动作时，材质预览中即可看到轻微的呼吸式浮动。
- **动作跟随**：烘焙头、眼骨骼、眨眼形态键与手动注视关键帧，把弹性偏移写入独立动作，不改原动画。
- **通用与旧版并存**：通用绑定基于几何节点修改器，可随时解绑；同时保留 1.0 旧版向量材质的升级通道。

## 环境要求

| 项目 | 要求 |
| --- | --- |
| Blender | 5.3 及以上（几何节点修改器接口） |
| 界面语言 | 中文（面板与提示为中文，暂未提供英文界面翻译） |
| 授权 | GPL-3.0-only |

## 安装

1. 在本仓库的 **Releases** 中下载 `Moli_Eyes_2.0.zip`，保留 ZIP 格式。
2. 打开 Blender 的 **编辑 → 偏好设置 → 插件**，从右上角菜单选择 **从磁盘安装**，选中这个 ZIP。
3. 启用 **Moli · 果冻眼 | Jelly Eyes**。从 1.0 升级后，请保存工作并重启 Blender。

> 若之前装过 1.0（模块名 `yyb_jelly`）或早期 2.0 预览包，请先在插件列表里停用并移除旧插件，再安装本包，避免新旧两个插件同时注册。

## 第一次绑定

1. 进入物体模式，选中眼睛所在的网格。鼠标移到 3D 视图，按 **N**，打开 **果冻眼**。
2. 在材质列表选择虹膜，例如 `EYES` 或 `iris`，点击 **绑定当前材质**。自定义名称也可以使用。左右眼各用一个材质时，分别绑定两次。
3. 打开材质预览，播放时间轴查看待机微动。想马上看一次弹跳，点击 **从当前帧回弹**，再向后播放。

插件根据材质所占的网格区域测量双眼。若虹膜直接画在整张脸的贴图上，请先把虹膜区域分配给独立材质。**自动联动高光** 会根据材质名和位置寻找同一网格上的眼神光，例如 `eye_hi`、`eye_hi2` 和 `HL`。绑定后可以在面板里核对联动列表。

![通用绑定演示（另一角色）](docs/demo_generic.gif)

## 跟随角色动作

导入动作后，展开 **动作跟随**，点击 **烘焙动作回弹**。启用预览范围时只采样该范围，适合先试一小段。插件会采样可识别的头部和眼睛骨骼、眨眼形态键及手动注视关键帧。修改动作、帧率或时间重映射后，请重新烘焙。

| 希望得到的效果 | 调节方式 |
| --- | --- |
| 静止时更安静 | 降低「待机微动」或「待机速度」 |
| 转眼时高光跟得更松 | 提高「高光惯性」，需要独立的高光材质 |
| 睁眼后更快停稳 | 提高「阻尼比」，然后重新烘焙 |
| 手动安排视线 | 给「水平注视」和「垂直注视」插入关键帧 |

通用绑定使用几何节点修改器，优先利用合适的 UV 做瞳心形变，也能直接移动独立的眼部网格。关闭 **启用果冻眼** 可以对比原效果。选择已经绑定的材质，点击 **解除当前绑定** 即可移除对应修改器。

## 常见问题

- **点击绑定后没有反应？** 确认当前处于物体模式，且选中了网格上已分配给虹膜的那个材质槽。
- **高光没有跟着动？** 高光需要独立材质；若与虹膜共用材质，请先拆分，再重新绑定。
- **改了动作后回弹位置不对？** 弹性偏移基于烘焙结果，修改动作、帧率或时间重映射后重新点击 **烘焙动作回弹**。
- **旧版「澄光」工程怎么升级？** 选中原来的面部网格，面板会出现 **同时升级 1.0 旧版向量材质**，按提示完成绑定。

## 从源码打包

仓库根目录的七个 Python 文件组成插件，`docs/` 仅用于 README 展示，不参与打包。手动打包时：

1. 新建 `moli_eyes/` 文件夹，放入 `__init__.py`、`graph.py`、`motion.py`、`regions.py`、`spring.py`、`universal.py`、`vectors.py` 和 `LICENSE`。
2. 将 `moli_eyes/` 文件夹压缩为 `Moli_Eyes_2.0.zip`（ZIP 内保留顶层 `moli_eyes/` 目录）。
3. 在 Blender 偏好设置中通过 **从磁盘安装** 选择该 ZIP。

模块目录名即插件在 Blender 里的注册路径，需保持为 `moli_eyes`；旧 `.blend` 工程里保存的节点组、修改器与自定义属性不依赖模块目录名，无需改动。

## 更新记录

版本变化见 [CHANGELOG.md](CHANGELOG.md)。

## English quick start

Download `Moli_Eyes_2.0.zip` from **Releases**. In Blender 5.3, go to **Edit → Preferences → Add-ons → Install from Disk** and enable Moli · Jelly Eyes. In Object Mode, select the mesh, open **N → 果冻眼**, choose the iris material and click **绑定当前材质**. Play the timeline in Material Preview. Use **动作跟随 → 烘焙动作回弹** to bake secondary motion after adding or editing an animation.

The iris needs its own material region. Bind separate left and right materials individually. Automatic catchlight detection checks names and proximity on the same mesh.

If you previously installed 1.0 (`yyb_jelly`) or an early 2.0 preview, disable and remove it before installing this package.

## 许可

本插件采用 [GNU General Public License v3.0](LICENSE)（`GPL-3.0-only`）。
