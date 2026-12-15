# CP2K 计算经验与避坑笔记

## 1. 小单胞先扩胞

CP2K 使用局域高斯基组，极小周期单胞中的镜像相互作用和受限自由度容易导致
`CELL_OPT` 出现非物理畸变。小单胞进行变胞优化前，通常应先扩胞；例如
`2×1×4` 超胞后再优化。

## 2. DFT+U 负能量警告

在含过渡金属的致密体系中，CP2K 可能输出：

```text
WARNING ... DFT+U energy contribution is negative ...
```

这是 Mulliken 电荷分割和局域基组重叠导致的数值警告，不能仅凭这一条判断
结构或计算失败。应结合：

- SCF 能量是否稳定；
- 总能量和受力是否合理；
- 磁矩是否异常；
- 最终收敛结果

共同判断。

## 3. Gamma 点策略

CP2K 的 GPW/局域基组架构对多 k 点支持有限，强行使用密集 k 点可能：

- 使重叠矩阵变成复数矩阵；
- 降低 OT 等算法的可用性；
- 增加性能开销；
- 触发部分高级功能限制。

实际操作中通常优先通过适度扩胞，在 Gamma 点下完成计算。

## 4. 排查 CP2K 运行时问题

优先检查：

1. `ldd cp2k.psmp | grep gomp` 是否使用系统 GCC `libgomp`；
2. `libnvrtc-builtins` 是否在 `LD_LIBRARY_PATH` 中；
3. 是否误 source toolchain setup 导致 MPI/PMIx 混用；
4. 输入文件是否存在、CP2K 实际读取的是哪个文件；
5. 是否混用了 CPU/GPU 版本或不同版本的 CP2K。

VASP 使用的是 PAW/平面波体系，CP2K 使用的是 GTH/MOLOPT 基组体系；
VASP 能正常运行不能直接证明同一结构的 CP2K GTH 基组组合一定无病态。
