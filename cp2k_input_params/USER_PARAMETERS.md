# CP2K 用户决策面参数清单（USER PARAMETERS）

全树有 2952 个段、27425 处参数；其中手册用粗体标为**常用/重要**的只有 **386 处 / 324 个不同名字**（1.4%）。本文件就是这份清单，另补 30 个「不写就没法启用功能」的关键入口子段。

> 分工：
> - 想知道**存在什么** → [`CP2K_INPUT_REFERENCE.txt`](CP2K_INPUT_REFERENCE.txt)（全量）
> - 想学**怎么写**（带完整示例）→ [`COMMON_SETTINGS.md`](COMMON_SETTINGS.md)（教程）
> - 想知道**该关心哪几个** → 本文件（英文原文）／[`USER_PARAMETERS_CHINESE.md`](USER_PARAMETERS_CHINESE.md)（中文版，条目相同）

**怎么读**：`类型 / 默认值` 取自手册；带 `◆` 的是子段（入口），
不带的是参数。⭐ 是手册自己的「常用」标注。

## 清单

- **`&ATOM`**
  - **`&METHOD`**
    - **`&XC`**
      - **`&HF`**
        - **`&RI`**
          - `EPS_FILTER` — `real` / `1.00000000E-009` — Filter threshold for DBT tensor contraction.
          - `MEMORY_CUT` — `integer` / `3` — Memory reduction factor.
          - `RI_METRIC` — `enum` / `HFX` — The type of RI operator.
      - **`&XC_GRID`**
        - `XC_DERIV` — `enum` / `PW` — The method used to compute the derivatives
- **`&FORCE_EVAL`**
  - `METHOD` — `enum` / `QS` — Selects the method used by this FORCE_EVAL section to compute energies, forces, and related properties.
  - `STRESS_TENSOR` — `enum` / `NONE` — Controls the calculation of the stress tensor.
  - **`&DFT`**
    - `AUTO_BASIS` — `string[ ]` / `X X` — Specify type and size of automatically generated auxiliary (RI) basis sets.
    - `BASIS_SET_FILE_NAME` — `string` / `BASIS_SET` — Name of a basis-set library file, optionally including a path.
    - `CHARGE` — `integer` / `0` — The total charge of the system
    - `MULTIPLICITY` — `integer` / `0` — Two times the total spin plus one.
    - `POTENTIAL_FILE_NAME` — `string` / `POTENTIAL` — Name of the pseudopotential library file, optionally including a path.
    - `SORT_BASIS` — `enum` / `DEFAULT` — Sorts basis functions according to a selected criterion.
    - `UKS` — `logical` / `F` — Requests a spin-polarized calculation using alpha and beta orbitals, i.e.
    - `WFN_RESTART_FILE_NAME` — `string` — Name of the wavefunction restart file, may include a path.
    - **`&AUXILIARY_DENSITY_MATRIX_METHOD`**
      - `ADMM_TYPE` — `enum` / `NONE` — Named ADMM variant from the literature.
      - `EXCH_CORRECTION_FUNC` — `enum` / `DEFAULT` — Exchange functional used for the ADMM correction.
    - **`&KG_METHOD`**
      - `COLORING_METHOD` — `enum` / `DSATUR` — Which algorithm to use for coloring.
      - `TNADD_METHOD` — `enum` / `EMBEDDING` — Algorithm to use for the calculation of the nonadditive kinetic energy.
    - **`&KPOINTS`**
      - `DEBUG_FULL_KPOINT_SYMMETRY` — `logical` / `T` — Use full atomic k-point symmetry also for DEBUG finite-difference points.
      - `EPS_SYMMETRY` — `real` / `1.00000000E-006` — Accuracy in k-point symmetry determination.
      - `GAMMA_CENTERED` — `logical` / `F` — Generate a gamma-centered variant of the Monkhorst-Pack or MacDonald mesh.
      - `INVERSION_SYMMETRY_ONLY` — `logical` / `F` — Restrict k-point reduction to k-space inversion (time-reversal) symmetry.
      - `KPOINT` — `real[4]` — Specify kpoint coordinates and weight.
      - `PARALLEL_GROUP_SIZE` — `integer` / `-1` — Number of MPI processes to be used for a single k-point.
      - `SCHEME` — `string[ ]` — K-point generation scheme.
      - `SYMMETRY` — `logical` / `F` — Use symmetry to reduce the number of kpoints.
      - `SYMMETRY_BACKEND` — `enum` / `K290` — Select the backend used to provide and apply atomic k-point symmetry operations.
      - `SYMMETRY_REDUCTION_METHOD` — `enum` / `K290` — Select the method used to reduce Monkhorst-Pack and MacDonald k-point meshes when atomic symmetry is enabled.
      - `UNITS` — `string` / `B_VECTOR` — Special k-points are defined either in units of reciprocal lattice vectors or in Cartesian coordinates in uni…
      - `VERBOSE` — `logical` / `F` — Verbose output information.
      - `WAVEFUNCTIONS` — `enum` / `COMPLEX` — Select whether real or complex wavefunctions should be used when allowed by the k-point set.
    - **`&LS_SCF`**
      - `EPS_FILTER` — `real` / `1.00000000E-006` — Threshold used for filtering matrix operations.
      - `EPS_SCF` — `real` / `1.00000000E-007` — Target accuracy for the SCF convergence in terms of change of the total energy per electron.
      - `RESTART_WRITE` — `logical` / `F` — Write the density matrix at the end of the SCF (currently requires EXTRAPOLATION_ORDER>0).
      - **`&PAO`**
        - `EPS_PAO` — `real` / `1.00000000E-005` — Convergence criteria for PAO optimization.
        - `LINPOT_REGULARIZATION_DELTA` — `real` / `0.00000000E+000` — Eigenvalue threshold used for regularization.
        - `MAX_CYCLES` — `integer` / `75` — Maximum number of PAO line search cycles for a given hamiltonian.
        - `MAX_PAO` — `integer` / `1000` — Maximum number of PAO basis optimization steps.
        - `MIXING` — `real` / `5.00000000E-001` — Mixing fraction of new and old optimizied solutions.
        - **`&LINE_SEARCH`**
          - `METHOD` — `enum` / `ADAPT` — Linesearch method.
        - **`&MACHINE_LEARNING`**
          - `GP_SCALE` — `real` / `5.00000000E-002` — Length scale used for Gaussian Process machine learning.
    - **`&MGRID`** ◆ — 平面波网格：CUTOFF/REL_CUTOFF，精度第一开关
      - `CUTOFF` — `real` / `2.80000000E+002 [Ry]` — Plane-wave cutoff of the finest real-space grid level.
      - `NGRIDS` — `integer` / `4` — Number of multigrid levels.
      - `PROGRESSION_FACTOR` — `real` / `3.00000000E+000` — Factor used to derive the cutoff of coarser multigrid levels when they are not given explicitly.
      - `REL_CUTOFF` — `real` / `4.00000000E+001 [Ry]` — Controls to which multigrid level a Gaussian product is mapped.
    - **`&POISSON`**
      - `PERIODIC` — `enum` / `XYZ` — Specifies the directions in which periodic boundary conditions apply to electrostatics.
      - `POISSON_SOLVER` — `enum` / `PERIODIC` — Specify which kind of solver to use to solve the Poisson equation.
      - **`&IMPLICIT`**
        - `BOUNDARY_CONDITIONS` — `enum` / `PERIODIC` — Specifies the type of boundary conditions.
    - **`&PRINT`** ◆ — 电子结构量输出（轨道、密度、布居、DOS）
      - **`&DOS`**
        - `DELTA_E` — `real` / `1.00000000E-003` — Energy spacing of the DOS/PDOS output grid.
        - `NLUMO` — `integer` / `0` — Number of unoccupied orbitals to include in the DOS/PDOS (-1=all).
        - **`&CURVE`**
          - `ENERGY_UNIT` — `enum` / `HARTREE` — Energy unit used for the printed DOS/PDOS energy axis.
          - `ENERGY_ZERO` — `enum` / `AUTO` — Reference energy used for the printed DOS/PDOS energy axis.
          - **`&BROADEN`**
            - `WIDTH` — `real` / `1.00000000E-001 [eV]` — Full width at half maximum (FWHM) of the DOS/PDOS broadening function.
        - **`&PDOS`**
          - `COMPONENTS` — `logical` / `F` — Print out PDOS distinguishing all angular momentum components.
      - **`&HIRSHFELD`**
        - `SHAPE_FUNCTION` — `enum` / `GAUSSIAN` — Type of shape function used for Hirshfeld partitioning.
      - **`&MO`**
        - `CARTESIAN` — `logical` / `F` — Print the MOs in the Cartesian basis instead of the default spherical basis.
        - `CARTESIAN_OVERLAP` — `logical` / `F` — Print the Cartesian overlap matrix in line with Cartesian MO coefficients.
        - `COEFFICIENTS` — `logical` / `F` — Print the MO coefficients (eigenvectors).
        - `ENERGIES` — `logical` / `F` — Print the MO energies (eigenvalues).
        - `MO_INDEX_RANGE` — `integer[2]` / `0 0` — Print only the requested subset of MOs.
        - `OCCUPATION_NUMBERS` — `logical` / `F` — Print the MO occupation numbers.
      - **`&MO_CUBES`**
        - `HOMO_LIST` — `integer[ ]` — If the printkey is activated controls the index of homos dumped as openPMD, eigenvalues are always all dumped.
        - `MAX_FILE_SIZE_MB` — `real` / `0.00000000E+000` — Limits the size of the cube file by choosing a suitable stride.
        - `NHOMO` — `integer` / `1` — If the printkey is activated controls the number of homos that dumped as cube (-1=all), eigenvalues are alway…
        - `NLUMO` — `integer` / `0` — If the printkey is activated controls the number of lumos that are printed and dumped as cube (-1=all)
        - `STRIDE` — `integer[ ]` / `2 2 2` — The stride (X,Y,Z) used to write the cube file (larger values result in smaller cube files).
        - `WRITE_CUBE` — `logical` / `T` — If the MO cube file should be written.
      - **`&MO_KP`**
        - `AO_EXPORT_TYPE` — `enum` / `GTO_BASIS` — How AO information is provided for interpreting MO coefficients.
      - **`&MO_MOLDEN`**
        - `GTO_KIND` — `enum` / `SPHERICAL` — Representation of Gaussian-type orbitals
        - `MARK_GHOST` — `logical` / `F` — Controls whether ghost atoms are marked in the [Atoms] block by setting their atomic number to zero.
        - `NLUMO` — `integer` / `0` — Number of unoccupied orbitals to include in the Molden file.
        - `WRITE_CELL` — `logical` / `F` — Controls whether the [Cell] block is written to the MOLDEN file.
        - `WRITE_PSEUDO` — `logical` / `F` — Controls whether the [Pseudo] block is written to the MOLDEN file.
      - **`&MO_OPENPMD`**
        - `HOMO_LIST` — `integer[ ]` — If the printkey is activated controls the index of homos dumped as openPMD, eigenvalues are always all dumped.
        - `NHOMO` — `integer` / `1` — If the printkey is activated controls the number of homos that dumped as openPMD (-1=all), eigenvalues are al…
        - `NLUMO` — `integer` / `0` — If the printkey is activated controls the number of lumos that are printed and dumped as openPMD (-1=all)
        - `OPENPMD_CFG` — `string` / `{}` — Inline runtime config for openPMD output.
        - `OPENPMD_CFG_FILE` — `string` — Runtime config file for openPMD output.
        - `STRIDE` — `integer[ ]` / `1 1 1` — The stride (X,Y,Z) used to write the openPMD file (larger values result in smaller openPMD files).
      - **`&STM`**
        - `APPEND` — `logical` / `F` — append the cube files when they already exist
        - `BIAS` — `real[ ]` / `0.00000000E+000 [eV]` — Bias energy for scanning tunneling microscopy (STM) image generation.
        - `NLUMO` — `integer` / `0` — If the printkey is activated controls the number of additional lumos that are computed to be able to reproduc…
        - `REF_ENERGY` — `real` / `0.00000000E+000 [eV]` — By default the reference energy is the Fermi energy.
        - `STRIDE` — `integer[ ]` / `2 2 2` — The stride (X,Y,Z) used to write the cube file (larger values result in smaller cube files).
        - `TH_TORB` — `enum` / `S` — Tip orbital symmetry in Tersoff-Hamann approximation to compute STM images
      - **`&TREXIO`**
        - `CARTESIAN` — `logical` / `F` — Store the MOs in the Cartesian basis instead of the default spherical basis.
        - `FILENAME` — `string` / `TREXIO` — Body of Filename for the trexio file.
        - `FULL_KPOINT_GRID` — `logical` / `F` — For symmetry-reduced k-point SCF calculations, export MOs on the full unreduced k-point grid instead of the i…
        - `REUSE_SCF_MOS` — `logical` / `T` — When FULL_KPOINT_GRID is active, try to reconstruct the full-grid MO coefficients from the symmetry-reduced S…
      - **`&WANNIER90`**
        - `ADDED_MOS` — `integer` / `0` — Number of MOs/Bands added to the Band Structure calculation.
        - `EXCLUDE_BANDS` — `integer[ ]` — List of Bands excluded in the Wannier calculation.
        - `KPOINTS_SOURCE` — `enum` / `MP_GRID` — Select the k-point source for the Wannier90 export.
        - `MP_GRID` — `integer[ ]` / `10 10 10` — The dimensions of the Monkhorst-Pack k-point grid.
        - `REUSE_SCF_MOS` — `logical` / `T` — Try to reuse the SCF k-point MO coefficients when KPOINTS_SOURCE SCF is active.
        - `USE_BLOCH_PHASES` — `logical` / `F` — Apply the CP2K Bloch-phase gauge to complete exported band subspaces and write an explicit identity .amn proj…
        - `VALIDATE_REUSE_SCF_MOS` — `logical` / `F` — When KPOINTS_SOURCE SCF and REUSE_SCF_MOS are active, first build a full-mesh diagonalization reference and v…
        - `WANNIER_FUNCTIONS` — `integer` / `0` — Number of Wannier functions to be calculated.
    - **`&QS`** ◆ — Quickstep 主设置（GPW/GAPW、积分阈值）
      - `EPSFIT` — `real` / `1.00000000E-004` — GAPW: tolerance controlling the split of Gaussian basis functions into hard atom-centered and soft grid-expan…
      - `EPSRHO0` — `real` / `1.00000000E-006` — GAPW: tolerance used to determine the range of the V(rho0-rho0_soft) compensation contribution.
      - `EPSSVD` — `real` / `1.00000000E-008` — GAPW: tolerance used in the singular value decomposition of the projector matrix.
      - `EPS_DEFAULT` — `real` / `1.00000000E-010` — Try setting all EPS_xxx to values leading to an energy correct up to EPS_DEFAULT
      - `EXTRAPOLATION` — `enum` / `ASPC` — Extrapolation strategy for the wavefunction during e.g.
      - `EXTRAPOLATION_ORDER` — `integer` / `3` — Order for the PS, ASPC extrapolation (typically 2-4) or order for the GEXT_PROJ, GEXT_PROJ_QTR extrapolation…
      - `METHOD` — `enum` / `GPW` — Specifies the electronic structure method that should be employed
      - **`&CDFT`**
        - `STRENGTH` — `real[ ]` / `0.00000000E+000` — Constraint force constants (Lagrange multipliers).
        - `TARGET` — `real[ ]` / `0.00000000E+000` — Constraint target values.
        - `TYPE_OF_CONSTRAINT` — `enum` / `NONE` — Specifies the type of constraint used.
        - **`&ATOM_GROUP`**
          - `ATOMS` — `integer[ ]` — Specifies the list of atoms that are included in the constraint group.
          - `COEFF` — `real[ ]` — Defines coefficients for the atoms in the list of atoms.
          - `CONSTRAINT_TYPE` — `enum` / `CHARGE` — Determines what type of constraint to apply.
          - `FRAGMENT_CONSTRAINT` — `logical` / `F` — Use a fragment based constraint.
        - **`&BECKE_CONSTRAINT`**
          - `ADJUST_SIZE` — `logical` / `F` — Adjust Becke cell boundaries with atomic radii to generate a heteronuclear cutoff profile.
          - `ATOMIC_RADII` — `real[ ]` / `[angstrom]` — Defines atomic radii to generate a heteronuclear cutoff profile.
          - `CAVITY_CONFINE` — `logical` / `F` — Activates Gaussian cavity confinement.
          - `CUTOFF_TYPE` — `enum` / `GLOBAL` — Specifies the type of cutoff used when building the Becke weight function.
        - **`&HIRSHFELD_CONSTRAINT`**
          - `GAUSSIAN_SHAPE` — `enum` / `DEFAULT` — Specifies the type of Gaussian used for SHAPE_FUNCTION GAUSSIAN.
          - `SHAPE_FUNCTION` — `enum` / `GAUSSIAN` — Type of shape function used for Hirshfeld partitioning.
        - **`&OUTER_SCF`**
          - `EPS_SCF` — `real` / `1.00000000E-005` — The target gradient of the outer SCF variables.
          - `OPTIMIZER` — `enum` / `NONE` — Method used to bring the outer loop to a stationary point
          - **`&CDFT_OPT`**
            - `JACOBIAN_FREQ` — `integer[2]` / `1 1` — Defines parameters that control how often the explicit Jacobian is built, which is needed by some optimizers.
      - **`&LRIGPW`**
        - `LRI_OVERLAP_MATRIX` — `enum` / `INVERSE` — Specifies whether to calculate the inverse or the pseudoinverse of the overlap matrix of the auxiliary basis…
        - `MAX_CONDITION_NUM` — `real` / `2.00000000E+001` — If AUTOSELECT is chosen for LRI_OVERLAP_MATRIX, this keyword specifies that the pseudoinverse is calculated o…
        - `SHG_LRI_INTEGRALS` — `logical` / `T` — Uses the SHG (solid harmonic Gaussian) integral scheme instead of Obara-Saika References: Golze2017
      - **`&XTB`**
        - `CHECK_ATOMIC_CHARGES` — `logical` / `T` — Stop calculation if atomic charges are outside chemical range.
        - `COULOMB_INTERACTION` — `logical` / `T` — Use Coulomb interaction terms (electrostatics + TB3);
        - `COULOMB_LR` — `logical` / `T` — Use Coulomb LR (1/r) interaction terms;
        - `DO_EWALD` — `logical` / `F` — Deprecated debug override for the xTB Ewald treatment.
        - `DO_NONBONDED` — `logical` / `F` — Controls the computation of real-space (short-range) nonbonded interactions as correction to xTB.
        - `GFN_TYPE` — `enum` / `1` — Selects the xTB backend.
        - `TB3_INTERACTION` — `logical` / `T` — Use TB3 interaction terms;
        - `USE_HALOGEN_CORRECTION` — `logical` / `T` — Use XB interaction term
        - **`&NONBONDED`**
          - **`&GENPOT`**
            - `FUNCTION` — `string` — Specifies the functional form in mathematical notation.
            - `PARAMETERS` — `string[ ]` — Defines the parameters of the functional form
            - `VARIABLES` — `string[ ]` — Defines the variable of the functional form.
        - **`&PARAMETER`**
          - `PARAM_FILE_NAME` — `string` / `xTB_parameters` — Specify file that contains all xTB default parameters.
          - `PARAM_FILE_PATH` — `string` — Specify the directory with the xTB parameter file.
        - **`&TBLITE`**
          - `ACCURACY` — `real` / `1.00000000E+000` — Numerical accuracy factor for the CP2K/tblite backend.
          - `METHOD` — `enum` / `GFN2` — Selects the xTB Hamiltonian model used by tblite.
          - `PARAM` — `string` — Custom tblite parametrization file.
    - **`&REAL_TIME_PROPAGATION`**
      - `APPLY_DELTA_PULSE` — `logical` / `F` — Applies a delta kick to the initial wfn (only RTP for now - the EMD case is not yet implemented).
      - `DELTA_PULSE_DIRECTION` — `integer[3]` / `1 0 0` — Direction of the applied electric field.
      - `DELTA_PULSE_SCALE` — `real` / `1.00000000E-003` — Scale the k vector, which for PERIODIC .FALSE.
      - `DENSITY_PROPAGATION` — `logical` / `F` — The density matrix is propagated instead of the molecular orbitals.
      - `EPS_ITER` — `real` / `1.00000000E-007` — Convergence criterion for the self consistent propagator loop.
      - `EXP_ACCURACY` — `real` / `1.00000000E-009` — Accuracy for the taylor and pade approximation.
      - `INITIAL_WFN` — `enum` / `SCF_WFN` — Controls the initial WFN used for propagation.
      - `MAT_EXP` — `enum` / `ARNOLDI` — Which method should be used to calculate the exponential in the propagator.
      - `MAX_ITER` — `integer` / `10` — Maximal number of iterations for the self consistent propagator loop.
      - `PERIODIC` — `logical` / `T` — Apply a delta-kick that is compatible with periodic boundary conditions for any value of DELTA_PULSE_SCALE.
      - **`&FT`**
        - `DAMPING` — `real` / `-1.00000000E+000 [fs]` — Numerical Fourier transform (required for calculation of MOMENTS_FT and POLARIZABILITY) can oscillate when th…
        - `START_TIME` — `real` / `0.00000000E+000 [fs]` — The starting time from which damping is applied and from which on the trace is considered for the Fourier tra…
        - **`&PADE`**
          - `E_MAX` — `real` / `2.72113839E+003 [eV]` — The maximum energy of the Padé interpolation output.
          - `E_MIN` — `real` / `0.00000000E+000 [eV]` — The minimum energy of the Padé interpolation output.
          - `E_STEP` — `real` / `2.00000000E-002 [eV]` — The energy resolution of the Padé interpolation output.
          - `FIT_E_MAX` — `real` / `-2.72113839E+001 [eV]` — The upper boundary in energy for the points used in the fitting of Padé parameters.
          - `FIT_E_MIN` — `real` / `-2.72113839E+001 [eV]` — The lower boundary in energy for the points used in the fitting of Padé parameters.
      - **`&PRINT`**
        - **`&PROJECTION_MO`**
          - `REF_MO_INDEX` — `integer[ ]` / `1` — Indexes of the reference MO read from the .wfn reference file (see REF_MO_FILE_NAME).
          - `SUM_ON_ALL_REF` — `logical` / `F` — Set to .TRUE. in order to sum all the projections done over the required MO_REF_INDEX for each TD MOs.
          - `SUM_ON_ALL_TD` — `logical` / `F` — Set to .TRUE. in order to sum the projection done over all on TD MOs on the required MO_REF_INDEX.
          - `TD_MO_INDEX` — `integer[ ]` / `1` — Indexes of the time dependent MOs to project on the reference MOs.
        - **`&RESTART`**
          - **`&EACH`**
            - `MD` — `integer` / `20` — Iteration level for the MD steps.
    - **`&SCF`** ◆ — SCF 迭代控制：收敛阈值与步数
      - `ADDED_MOS` — `string[ ]` / `0` — Number of additional molecular orbitals added for each spin channel.
      - `EPS_SCF` — `real` / `1.00000000E-005` — Target convergence threshold for the inner SCF cycle.
      - `EXTERNAL_DENSITY_FILE_NAME` — `string` — Cube file containing the electron density used when SCF_GUESS is EXTERNAL_DENSITY.
      - `IGNORE_CONVERGENCE_FAILURE` — `logical` / `F` — If true, only a warning is issued if an SCF iteration has not converged.
      - `MAX_SCF` — `integer` / `50` — Maximum number of inner SCF iterations for one electronic optimization.
      - `SCF_GUESS` — `enum` / `ATOMIC` — Selects how the initial wavefunction or density matrix is generated.
      - **`&DIAGONALIZATION`** ◆ — 传统对角化求解器；金属/smearing 走这条
        - `ALGORITHM` — `enum` / `STANDARD` — Algorithm to be used for diagonalization
        - `EPS_JACOBI` — `real` / `0.00000000E+000` — Below this threshold value for the SCF convergence the pseudo-diagonalization method using Jacobi rotations i…
      - **`&MIXING`** ◆ — 对角化模式的密度混合（收敛震荡就调它）
        - `METHOD` — `enum` / `DIRECT_P_MIXING` — Mixing method to be applied
      - **`&MOM`** ◆ — 钉住轨道占据，锁定特定自旋态
      - **`&OT`** ◆ — 轨道变换求解器（大体系推荐）；与对角化互斥
        - `ALGORITHM` — `enum` / `STRICT` — Algorithm to be used for OT
        - `ENERGIES` — `logical` / `F` — Optimize auxiliary orbital energies for Mermin smearing in direct SCF%OT (requires ROTATION and smearing to b…
        - `LINESEARCH` — `enum` / `2PNT` — 1D line search algorithm to be used with the OT minimizer, in increasing order of robustness and cost.
        - `MINIMIZER` — `enum` / `CG` — Minimizer to be used with the OT method
        - `OCCUPATION_PRECONDITIONER` — `logical` / `F` — Augment the direct SCF%OT orbital metric with coupled fixed-N occupation response.
        - `PRECONDITIONER` — `enum` / `FULL_KINETIC` — Type of preconditioner to be used with all minimization schemes.
        - `ROTATION` — `logical` / `F` — Introduce additional variables so that rotations of the occupied subspace are allowed as well, only needed fo…
      - **`&OUTER_SCF`** ◆ — 两层 SCF（外层收敛）
        - `MAX_SCF` — `integer` / `50` — Maximum number of outer SCF loops.
      - **`&SMEAR`** ◆ — 分数占据/展宽；金属性体系必需
        - `ELECTRONIC_TEMPERATURE` — `real` / `3.00000000E+002 [K]` — Electronic temperature used for Fermi-Dirac smearing.
        - `METHOD` — `enum` / `GAUSSIAN` — Selects the smearing method to apply.
        - `SIGMA` — `real` / `2.00000000E-003 [hartree]` — Smearing width sigma (in energy units) in the case of Gaussian, Methfessel-Paxton or Marzari-Vanderbilt smear…
    - **`&XAS_TDP`**
      - `EPS_FILTER` — `real` / `1.00000000E-010` — The threshold used for sparse matrix operations
      - `EPS_PGF_XAS` — `real` — The threshold used to determine the spatial extent of all primitive Gaussian functions used for the construct…
      - `EXCITATIONS` — `enum` / `RCS_SINGLET` — Specify the type of excitation to consider.
      - `GRID` — `string[3]` — Specification of the atomic angular and radial grids for a given atomic kind.
      - `SPIN_ORBIT_COUPLING` — `logical` / `F` — Whether spin-orbit coupling should be added.
      - **`&DONOR_STATES`**
        - `N_SEARCH` — `integer` / `-1` — Number of MOs (per spin) to search to find specified donor core orbitals, starting from the lowest in energy…
      - **`&GW2X`**
        - `C_OS` — `real` / `1.00000000E+000` — Opposite-spin scling factor.
        - `C_SS` — `real` / `1.00000000E+000` — Same-spin scling factor.
        - `EPS_GW2X` — `real` / `1.00000000E-002` — Convergence threshold for GW2X iterations (in eV)
        - `MAX_GW2X_ITER` — `integer` / `10` — Maximum number of iterations for GW2X
        - `PSEUDO_CANONICAL` — `logical` / `T` — Whether the pseudo-canonical version of GW2X should be used (versus only using the diagonal of the generalize…
        - `XPS_ONLY` — `logical` / `F` — If set to .TRUE., only run GW2X calculations for XPS spectroscopy and ignore all XAS calculations.
      - **`&KERNEL`**
        - `RI_REGION` — `real` / `0.00000000E+000` — The region defined by a sphere of the given radius around the excited atom defining which RI_XAS basis elemen…
    - **`&XC`**
      - **`&HF`**
        - **`&MEMORY`**
          - `MAX_MEMORY` — `integer` / `512` — Defines the maximum amount of memory [MiB] to be consumed by the full HFX module.
        - **`&RI`**
          - `EPS_FILTER` — `real` / `1.00000000E-009` — Filter threshold for DBT tensor contraction.
          - `EPS_PGF_ORB` — `real` / `1.00000000E-005` — Sets precision of the integral tensors.
          - `KP_NGROUPS` — `integer` / `1` — The number of MPI subgroup that work in parallel during the SCF.
          - `KP_USE_DELTA_P` — `logical` / `T` — This kweyword controls whether the KS matrix at each SCF cycle is built by adding the contribution of the den…
          - `RI_METRIC` — `enum` / `HFX` — The type of RI operator.
          - **`&PRINT`**
            - `KP_RI_MEMORY_ESTIMATE` — `logical` / `F` — Calculate and print a rough upper bound estimate of the memory required to run a RI-HFXk ENERGY calculation.
            - `KP_RI_PROGRESS_BAR` — `logical` / `F` — Whether a progress bar for individual SCF steps should be printed.
        - **`&SCREENING`**
          - `SCREEN_ON_INITIAL_P` — `logical` / `F` — Screen on an initial density matrix.
      - **`&VDW_POTENTIAL`** ◆ — 色散修正（D3、VV10…）
      - **`&WF_CORRELATION`**
        - `GROUP_SIZE` — `integer` / `1` — Group size used in the computation of GPW and MME integrals and the MP2 correlation energy.
        - `SCALE_S` — `real` / `1.00000000E+000` — Scaling factor of the singlet energy component (opposite spin, OS) of the MP2, RI-MP2 and SOS-MP2 correlation…
        - `SCALE_T` — `real` / `1.00000000E+000` — Scaling factor of the triplet energy component (same spin, SS) of the MP2 and RI-MP2 correlation energy.
        - **`&CANONICAL_GRADIENTS`**
          - `DOT_PRODUCT_BLKSIZE` — `integer` / `-1` — Dot products for the calculation of the RPA/SOS-MP2 density matrices are calculated in batches of the size gi…
          - `EPS_CANONICAL` — `real` / `1.00000000E-007` — Threshold under which a given ij or ab pair is considered to be degenerate and its contribution to the densit…
          - `MAX_PARALLEL_COMM` — `integer` / `2` — Sets the maximum number of parallel communication steps of the non-blocking communication scheme.
        - **`&INTEGRALS`**
          - `ERI_METHOD` — `enum` / `DEFAULT` — Method for calculating periodic electron repulsion integrals (MME method is faster but experimental, forces n…
        - **`&RI_RPA`**
          - `QUADRATURE_POINTS` — `integer` / `40` — Number of quadrature points for the RI-RPA numerical integration.
          - `RSE` — `logical` / `F` — Decide whether to add singles correction.
          - `SCALE_RPA` — `real` / `1.00000000E+000` — Scales RPA energy contributions (RPA, exchange correction).
          - **`&GW`**
            - `SELF_CONSISTENCY` — `enum` / `G0W0` — Decide the level of self-consistency of eigenvalues (= quasiparticle energies = single-electron energies) in…
            - **`&BSE`**
              - `BSE_DIAG_METHOD` — `enum` / `FULLDIAG` — Method for BSE calculations.
              - `ENERGY_CUTOFF_EMPTY` — `real` / `-2.72113839E+001 [eV]` — Remove all orbitals with indices a,b from A_ia,jb and B_ia,jb with energy difference to LUMO level larger tha…
              - `ENERGY_CUTOFF_OCC` — `real` / `-2.72113839E+001 [eV]` — Remove all orbitals with indices i,j from A_ia,jb and B_ia,jb with energy difference to HOMO level larger tha…
              - `EPS_X` — `real` / `1.00000000E-001` — Threshold for printing contributions of singleparticle transitions, i.e.
              - `NUM_PRINT_EXC` — `integer` / `25` — Number of printed excitation levels with respective energies and oscillator strengths.
              - `NUM_PRINT_EXC_DESCR` — `integer` / `0` — Number of excitation levels for which the exciton descriptors are computed.
              - `SPIN_CONFIG` — `enum` / `SINGLET` — Choose between calculation of singlet or triplet excitation (cf.
              - `TDA` — `enum` / `ON` — Level of approximation applied to BSE calculations.
              - **`&BSE_ITERAT`**
                - `NUM_EXC_EN` — `integer` / `10` — Number of lowest excitation energies computed and printed.
              - **`&BSE_SPECTRUM`**
                - `ETA_LIST` — `real[ ]` / `1.00000000E-002 [eV]` — List of broadening of the peaks in the optical absorption spectrum.
              - **`&NTO_ANALYSIS`**
                - `CUBE_FILES` — `logical` / `T` — Print NTOs on Cube Files
          - **`&HF`**
            - **`&MEMORY`**
              - `MAX_MEMORY` — `integer` / `512` — Defines the maximum amount of memory [MiB] to be consumed by the full HFX module.
      - **`&XC_FUNCTIONAL`** ◆ — 泛函选择：名字写在段名后面，如 &XC_FUNCTIONAL PBE
  - **`&MIXED`**
    - `MIXING_TYPE` — `enum` / `LINEAR_COMBINATION` — The type of mixing to be employed
    - `NGROUPS` — `integer` — Gives the wanted number of groups.
    - **`&MIXED_CDFT`**
      - `DLB` — `logical` / `F` — Controls the activation of dynamic load balancing during a mixed CDFT calculation.
      - `FORCE_STATES` — `integer[2]` / `1 2` — Defines the CDFT states used to translate the system.
      - `LAMBDA` — `real` — Specify the mixing parameter lambda in the formula.
      - `LOWDIN` — `logical` / `F` — Compute the CDFT electronic coupling element using Lowdin orthogonalization.
      - `PARALLEL_BUILD` — `logical` / `F` — Build CDFT weight function and gradients in parallel on all N MPI processors before starting the CDFT SCF cal…
      - `WFN_OVERLAP` — `logical` / `F` — Compute the CDFT electronic coupling element using the wavefunction overlap method in addition to the standar…
  - **`&MM`**
    - **`&FORCEFIELD`**
      - `PARM_FILE_NAME` — `string` — Specifies the filename that contains the parameters of the FF.
      - **`&NONBONDED`**
        - **`&ACE`**
          - `ATOMS` — `string[ ]` — Defines the atomic species.
          - `POT_FILE_NAME` — `string` / `test.yaml` — Specifies the filename that contains the ACE potential parameters.
        - **`&DEEPMD`**
          - `ATOMS` — `string[ ]` — Defines the atomic kinds involved in the Deep Potential.
          - `ATOMS_DEEPMD_TYPE` — `integer[ ]` — Specifies the atomic TYPE for the DeePMD-kit potential.
        - **`&MACE`**
          - `ATOMS` — `string[ ]` — Defines the atomic kinds involved in the MACE potential.
          - `POT_FILE_NAME` — `string` — Specifies the filename that contains the exported MACE model.
        - **`&NEQUIP`**
          - `ATOMS` — `string[ ]` — Defines the atomic kinds involved in the NEQUIP potential.
          - `MODEL_TYPE` — `string` — Specifies the type of model used.
          - `POT_FILE_NAME` — `string` — Specifies the filename that contains the NEQUIP model.
  - **`&PRINT`** ◆ — 受力/应力等输出控制
  - **`&PROPERTIES`**
    - **`&BANDSTRUCTURE`**
      - **`&DOS`**
        - `KPOINTS` — `integer[3]` / `-1 -1 -1` — Monkhorst-Pack k-point mesh of size N_x, N_y, N_z for calculating the density of states (DOS).
      - **`&GW`**
        - `CUTOFF_RADIUS_RI` — `real` / `3.00000000E+000 [angstrom]` — The cutoff radius (in Angstrom) for the truncated Coulomb operator.
        - `EPS_FILTER` — `real` / `1.00000000E-008` — Determines a threshold for the DBCSR based sparse multiplications.
        - `MEMORY_PER_PROC` — `real` / `-1.00000000E+000` — Specify the available memory per MPI process (in GB).
        - `NUM_TIME_FREQ_POINTS` — `integer` / `30` — Number of discrete points for the imaginary-time grid and the imaginary-frequency grid.
        - `REGULARIZATION_RI` — `real` / `-1.00000000E+000` — Regularization applied to the GW RI fitting matrix \(M_{PQ}\).
    - **`&BSE`**
      - `MEMORY_PER_PROC` — `real` / `-1.00000000E+000` — Memory per MPI rank in GB available to the BSE, the counterpart of MEMORY_PER_PROC in the GW section.
      - **`&NTO_ANALYSIS`**
        - `CUBE_FILES` — `logical` / `T` — Print NTOs on Cube Files
    - **`&RESP`**
      - `INTEGER_TOTAL_CHARGE` — `logical` / `T` — Forces the total charge to be integer
      - `RESTRAIN_HEAVIES_STRENGTH` — `real` / `1.00000000E-006` — If defined, enforce the restraint of non-hydrogen atoms to zero.
      - `RESTRAIN_HEAVIES_TO_ZERO` — `logical` / `T` — Restrain non-hydrogen atoms to zero.
      - `USE_REPEAT_METHOD` — `logical` / `F` — Fits the variance of the potential, i.e.
      - **`&CONSTRAINT`**
        - `ATOM_COEF` — `real[ ]` — Defines the coefficient of the atom in this linear constraint
        - `ATOM_LIST` — `integer[ ]` — Defines the list of atoms involved in this constraint
        - `TARGET` — `real` / `0.00000000E+000` — the target value for the constraint
      - **`&RESTRAINT`**
        - `STRENGTH` — `real` / `1.00000000E-003` — the target value for the constraint
      - **`&SLAB_SAMPLING`**
        - `ATOM_LIST` — `integer[ ]` — Specifies the list of indexes of atoms used to define the region for the RESP fitting.
        - `LENGTH` — `real` / `3.00000000E+000 [angstrom]` — Length of the sampling box, i.e.
        - `RANGE` — `real[2]` / `[angstrom]` — Range where the fitting points are sampled.
        - `SURF_DIRECTION` — `enum` / `Z` — Specifies what above the surface means.
      - **`&SPHERE_SAMPLING`**
        - `AUTO_RMAX_SCALE` — `real` / `1.00000000E+002` — IF RMAX or RMAX_KIND keywords are not present, defines the maximumn distance a fit point is away from an atom…
        - `AUTO_RMIN_SCALE` — `real` / `1.00000000E+000` — IF RMIN or RMIN_KIND keywords are not present, defines the minimum distance a fit point is away from an atom…
        - `AUTO_VDW_RADII_TABLE` — `enum` / `CAMBRIDGE` — Select which vdW radii table to use for automatic determination of RMIN_KIND and RMAX_KIND if those are not d…
        - `RMAX` — `real` / `2.50000000E+000 [angstrom]` — Specifies the maximum distance a fit point is away from an atom.
        - `RMAX_KIND` — `string[ ]` — Specifies the maximum distance a fit point is away from an atom of a given kind
        - `RMIN` — `real` / `2.10000000E+000 [angstrom]` — Specifies the minimum distance a fit point is away from an atom.
        - `RMIN_KIND` — `string[ ]` — Specifies the minimum distance a fit point is away from an atom of a given kind
    - **`&TDDFPT`**
      - `CONVERGENCE` — `real` / `1.00000000E-005 [hartree]` — Target accuracy for excited state energies.
      - `EOS_SHIFT` — `real` / `0.00000000E+000 [eV]` — Constant shift of open shell eigenvalues.
      - `EV_SHIFT` — `real` / `0.00000000E+000 [eV]` — Constant shift of virtual state eigenvalues.
      - `KERNEL` — `enum` / `FULL` — Options to compute the kernel
      - `MIN_AMPLITUDE` — `real` / `5.00000000E-002` — The smallest excitation amplitude to print.
      - `NLUMO` — `integer` / `-1` — Number of unoccupied orbitals to consider.
      - `NSTATES` — `integer` / `1` — Number of excited states to converge.
      - `RESTART` — `logical` / `F` — Restart the TDDFPT calculation if a restart file exists
      - `RKS_TRIPLETS` — `logical` / `F` — Compute triplet excited states using spin-unpolarised molecular orbitals.
      - `WFN_RESTART_FILE_NAME` — `string` — Name of the wave function restart file, may include a path.
      - **`&DIPOLE_MOMENTS`**
        - `DIPOLE_FORM` — `enum` / `VELOCITY` — Form of dipole transition integrals.
        - `REFERENCE` — `enum` / `COM` — Reference point to calculate electric dipole moments using the dipole integrals in the length form.
        - `REFERENCE_POINT` — `real[3]` / `[bohr]` — User-defined reference point.
      - **`&PRINT`**
        - **`&FORCES`**
          - `LIST` — `integer[ ]` — Specifies a list of states for the force calculations.
          - `THRESHOLD` — `real` / `0.00000000E+000` — Threshold for oszillator strength to screen states.
        - **`&NAMD_PRINT`**
          - `PRINT_PHASES` — `logical` / `F` — Print phases of occupied and virtuals MOs.
      - **`&STDA`**
        - `DO_EWALD` — `logical` / `F` — Use Ewald type method for Coulomb interaction
        - `FRACTION` — `real` / `0.00000000E+000` — The fraction of TB Hartree-Fock exchange to use in the Kernel.
        - `MATAGA_NISHIMOTO_CEXP` — `real` / `-9.90000000E+001` — Exponent used in Mataga-Nishimoto formula for Coulomb (alpha).
        - `MATAGA_NISHIMOTO_XEXP` — `real` / `-9.90000000E+001` — Exponent used in Mataga-Nishimoto formula for Exchange (beta).
  - **`&QMMM`**
    - `E_COUPL` — `enum` / `NONE` — Selects the QM-MM coupling model used for the electrostatic interaction.
    - **`&IMAGE_CHARGE`**
      - `DETERM_COEFF` — `enum` / `CALC_MATRIX` — Specifies how the coefficients are determined.
      - `EXT_POTENTIAL` — `real` / `0.00000000E+000 [volt]` — External potential applied to the metal electrode
      - `IMAGE_MATRIX_METHOD` — `enum` / `MME` — Method for calculating the image matrix.
      - `MM_ATOM_LIST` — `integer[ ]` — List of MM atoms carrying an induced Gaussian charge.
      - `RESTART_IMAGE_MATRIX` — `logical` / `F` — Restart the image matrix.
      - `WIDTH` — `real` / `3.00000000E+000 [angstrom^-2]` — Specifies the value of the width of the (induced) Gaussian charge distribution carried by each MM atom.
  - **`&RESCALE_FORCES`**
    - `MAX_FORCE` — `real` / `4.21648784E-002 [bohr^-1*hartree]` — Specify the Maximum Values of the force.
  - **`&SUBSYS`**
    - **`&CELL`**
      - `ABC` — `real[3]` / `[angstrom]` — Specify the lengths of the cell vectors A, B, and C, which defines the diagonal elements of h matrix for an o…
      - `ALPHA_BETA_GAMMA` — `real[3]` / `9.00000000E+001 9.00000000E+001 9.00000000E+001 [deg]` — Specify the angles between the vectors A, B and C when using the ABC keyword.
      - `PERIODIC` — `enum` / `XYZ` — Specify the directions for which periodic boundary conditions (PBC) will be applied.
      - `SYMMETRY` — `enum` / `NONE` — Imposes an initial cell symmetry, according to the convention that A lies along the X-axis, B is in the XY pl…
    - **`&KIND`** ◆ — 按元素给基组/赝势/初始磁矩
      - `BASIS_SET` — `string[ ]` — Selects a Gaussian basis set for this kind.
      - `GHOST` — `logical` / `F` — This keyword makes all atoms of this kind ghost atoms, i.e.
      - `LEBEDEV_GRID` — `integer` / `50` — GAPW: size of the angular Lebedev grid used for atom-centered integrations for this kind.
      - `MAGNETIZATION` — `real` / `0.00000000E+000` — The magnetization used in the atomic initial guess.
      - `PAO_BASIS_SIZE` — `integer` / `0` — The block size used for the polarized atomic orbital basis.
      - `POTENTIAL` — `string[ ]` — The type (ECP, ALL, GTH, UPS) and name of the pseudopotential for the defined kind.
      - `RADIAL_GRID` — `integer` / `50` — GAPW: number of radial grid points used for atom-centered integrations for this kind.
      - **`&DFT_PLUS_U`** ◆ — DFT+U：给该元素 L 与有效 U
      - **`&PAO_DESCRIPTOR`**
        - `BETA` — `real` / `1.00000000E+000` — Exponent of the Gaussian potential term.
        - `SCREENING` — `real` / `2.00000000E-001` — Exponent of the Gaussian screening.
      - **`&PAO_POTENTIAL`**
        - `BETA` — `real` / `1.00000000E+000` — Exponent of the Gaussian potential term.
    - **`&TOPOLOGY`**
      - `CONN_FILE_NAME` — `string` — Specifies the filename that contains the molecular connectivity.
- **`&GLOBAL`** ◆ — 任务类型、项目名、并行/输出全局设置
  - `DLAF_CHOLESKY_N_MIN` — `integer` / `1024` — Minimum matrix size for the use of the Cholesky decomposition from the DLA-Future library.
  - `DLAF_NEIGVEC_MIN` — `integer` / `1024` — Minimum number of eigenvectors for the use of the eigensolver from the DLA-Future library.
  - `PREFERRED_CHOLESKY_LIBRARY` — `enum` / `SCALAPACK` — Specifies Cholesky decomposition library to be used.
  - `PREFERRED_DIAG_LIBRARY` — `enum` / `ELPA` — Specifies the diagonalization library to be used.
  - `PRINT_LEVEL` — `enum` / `MEDIUM` — How much output is written out.
  - `PROJECT_NAME` — `string` / `PROJECT` — Name of the project (used to build the name of the trajectory, and other files generated by the program)
  - `RUN_TYPE` — `enum` / `ENERGY_FORCE` — Selects the top-level task CP2K should run, such as an energy, energy-and-force, molecular dynamics, geometry…
  - `WALLTIME` — `string` — Maximum execution time for this run.
- **`&MOTION`**
  - **`&BAND`** ◆ — NEB 微动弹性带；端点用 &REPLICA 给
    - **`&CONVERGENCE_CONTROL`** ◆ — NEB 收敛判据
    - **`&OPTIMIZE_BAND`** ◆ — 路径优化器选择（DIIS/SD/MD）
      - `OPT_TYPE` — `enum` / `DIIS` — Specifies the type optimizer used for the band
  - **`&CELL_OPT`** ◆ — 原子+晶胞同时优化（变胞）；与 &GEO_OPT 二选一
    - `CONSTRAINT` — `enum` / `NONE` — Imposes a constraint on the pressure tensor by fixing the specified cell components.
    - `EXTERNAL_PRESSURE` — `real[ ]` / `1.00000000E+002 0.00000000E+000 0.00000000E+000 0.00000000E+000 1.00000000E+002 0.00000000E+000 0.00000000E+000 0.00000000E+000 1.00000000E+002 [bar]` — Specifies the external pressure (1 value or the full 9 components of the pressure tensor) applied during the…
    - `KEEP_ANGLES` — `logical` / `F` — Keep angles between the cell vectors constant, but allow the lengths of the cell vectors to change independen…
    - `KEEP_SPACE_GROUP` — `logical` / `F` — Detect space group of the system and preserve it during optimization.
    - `KEEP_SYMMETRY` — `logical` / `F` — Keep the requested initial cell symmetry as specified in the FORCE_EVAL/SUBSYS/CELL section during cell optim…
    - `KEEP_VOLUME` — `logical` / `F` — Keep the volume of the cell constant during cell optimization.
    - `OPTIMIZER` — `enum` / `BFGS` — Specify which method to use to perform a geometry optimization.
    - `PRESSURE_TOLERANCE` — `real` / `1.00000000E+002 [bar]` — Specifies the Pressure tolerance (compared to the external pressure) to achieve during the cell optimization.
    - **`&BFGS`** ◆ — BFGS 优化器参数（信赖域、Hessian）
  - **`&CONSTRAINT`**
    - **`&COLLECTIVE`**
      - `INTERMOLECULAR` — `logical` / `F` — Specify if the constraint/restraint is intermolecular.
      - `TARGET_GROWTH` — `real` / `0.00000000E+000 [internal_cp2k]` — Specifies the rate at which the target value of the constrained collective variable changes during MD.
      - `TARGET_LIMIT` — `real` / `[internal_cp2k]` — Specifies the limit of the growth of the target value of the constrained collective variable.
    - **`&FIXED_ATOMS`**
      - `COMPONENTS_TO_FIX` — `enum` / `XYZ` — Specify which fractional components (X,Y,Z or combinations) of the atoms specified in the section will be con…
      - `LIST` — `integer[ ]` — Specifies a list of atoms to freeze.
  - **`&DRIVER`**
    - `HOST` — `string` / `localhost` — Host name for the i-PI server.
    - `PORT` — `integer` / `12345` — Port number for the i-PI server.
    - `UNIX` — `logical` / `F` — Use a UNIX socket rather than an INET socket.
  - **`&FREE_ENERGY`**
    - **`&METADYN`**
      - `NT_HILLS` — `integer` / `30` — Specify the maximum MD step interval between spawning two hills.
      - `WW` — `real` / `1.00000000E-001 [hartree]` — Specifies the height of the gaussian to spawn.
      - **`&METAVAR`**
        - `SCALE` — `real` / `[internal_cp2k]` — Specifies the scale factor for the following collective variable.
  - **`&GEO_OPT`** ◆ — 固定晶胞的原子位置优化；与 &CELL_OPT 二选一
    - `KEEP_SPACE_GROUP` — `logical` / `F` — Detect space group of the system and preserve it during optimization.
    - `MAX_DR` — `real` / `3.00000000E-003 [bohr]` — Convergence criterion for the maximum geometry change between the current and the last optimizer iteration.
    - `MAX_FORCE` — `real` / `4.50000000E-004 [bohr^-1*hartree]` — Convergence criterion for the maximum force component of the current configuration.
    - `MAX_ITER` — `integer` / `200` — Specifies the maximum number of geometry optimization steps.
    - `OPTIMIZER` — `enum` / `BFGS` — Specify which method to use to perform a geometry optimization.
    - `RMS_DR` — `real` / `1.50000000E-003 [bohr]` — Convergence criterion for the root mean square (RMS) geometry change between the current and the last optimiz…
    - `RMS_FORCE` — `real` / `3.00000000E-004 [bohr^-1*hartree]` — Convergence criterion for the root mean square (RMS) force of the current configuration.
    - `TYPE` — `enum` / `MINIMIZATION` — Specify which kind of geometry optimization to perform
    - **`&BFGS`** ◆ — BFGS 优化器参数（信赖域、Hessian）
      - `TRUST_RADIUS` — `real` / `2.50000000E-001 [angstrom]` — Trust radius used in BFGS.
      - `USE_MODEL_HESSIAN` — `logical` / `T` — Uses a model Hessian as initial guess instead of a unit matrix.
    - **`&CG`**
      - **`&LINE_SEARCH`**
        - `TYPE` — `enum` / `GOLD` — 1D line search algorithm to be used with the CG optimizer, in increasing order of robustness and cost.
        - **`&2PNT`**
          - `MAX_ALLOWED_STEP` — `real` / `2.50000000E-001 [internal_cp2k]` — Max allowed value for the line search step.
        - **`&GOLD`**
          - `INITIAL_STEP` — `real` / `2.00000000E-001 [internal_cp2k]` — Initial step size used, e.g.
    - **`&LBFGS`**
      - `PRINT_LEVEL` — `enum` / `LOW` — How much output is written out by the LBFGS algorithm.
      - `TRUST_RADIUS` — `real` / `-5.29177209E-001 [angstrom]` — Trust radius used in LBFGS.
      - `WANTED_PROJ_GRADIENT` — `real` / `1.00000000E-016 [internal_cp2k]` — Convergence criterion (overrides the general ones): Requested norm threshold of the gradient multiplied by th…
      - `WANTED_REL_F_ERROR` — `real` / `1.00000000E-016 [internal_cp2k]` — Convergence criterion (overrides the general ones): Requested relative error on the objective function of the…
  - **`&MC`**
    - `BOX2_FILE_NAME` — `string` — For GEMC, the name of the input file for the other box.
    - `ENSEMBLE` — `enum` / `TRADITIONAL` — Specify the type of simulation
    - `LBIAS` — `logical` / `F` — Dictates if we presample moves with a different potential.
    - `LSTOP` — `logical` / `F` — Makes nstep in terms of steps, instead of cycles.
    - `NSTEP` — `integer` / `100` — Specifies the number of MC cycles.
    - `RESTART` — `logical` / `F` — Read initial configuration from restart file.
  - **`&MD`** ◆ — 从头算分子动力学；系综由 ENSEMBLE 决定
    - `ANGVEL_TOL` — `real` / `[au_t^-1*bohr]` — The maximum accepted angular velocity.
    - `ANGVEL_ZERO` — `logical` / `F` — Set the initial angular velocity to zero.
    - `COMVEL_TOL` — `real` / `[au_t^-1*bohr]` — The maximum accepted velocity of the center of mass.
    - `ENSEMBLE` — `enum` / `NVE` — The ensemble/integrator that you want to use for MD propagation
    - `INITIALIZATION_METHOD` — `enum` / `DEFAULT` — This keyword selects which method to use to initialize MD.
    - `MAX_STEPS` — `integer` / `1000000000` — The number of MD steps to perform, counting from step 1
    - `STEPS` — `integer` / `3` — The number of MD steps to perform, counting from step_start_val.
    - `TEMPERATURE` — `real` / `3.00000000E+002 [K]` — The temperature in K used to initialize the velocities with init and pos restart, and in the NPT/NVT simulati…
    - `TEMP_TOL` — `real` / `0.00000000E+000 [K]` — The maximum accepted deviation of the (global) temperature from the desired target temperature before a resca…
    - `TIMESTEP` — `real` / `5.00000000E-001 [fs]` — The length of an integration step (in case RESPA the large TIMESTEP)
    - **`&BAROSTAT`** ◆ — 控压（NPT 必需）
      - `PRESSURE` — `real` / `0.00000000E+000 [bar]` — Initial pressure
      - `TIMECON` — `real` / `1.00000000E+003 [fs]` — Barostat time constant
      - `VIRIAL` — `enum` / `XYZ` — For NPT_F only: allows the screening of one or more components of the virial in order to relax the cell only…
    - **`&LANGEVIN`**
      - `GAMMA` — `real` / `0.00000000E+000 [fs^-1]` — Gamma parameter for the Langevin dynamics (LD)
    - **`&THERMAL_REGION`**
      - `DO_LANGEVIN_DEFAULT` — `logical` / `F` — If ENSEMBLE is set to LANGEVIN, controls whether the atoms NOT defined in the thermal regions to undergo lang…
      - **`&DEFINE_REGION`**
        - `DO_LANGEVIN` — `logical` / `T` — When ENSEMBLE is set to LANGEVIN, Controls whether the atoms in the thermal region should undergo Langevin MD.
        - `LIST` — `integer[ ]` — Specifies a list of atoms belonging to the region.
        - `TEMPERATURE` — `real` / `0.00000000E+000 [K]` — The temperature in K used to initialize the velocities of the atoms in this region.
    - **`&THERMOSTAT`** ◆ — 控温（NVT 必需）
      - `TYPE` — `enum` / `NOSE` — Specify the thermostat used for the constant temperature ensembles.
      - **`&CSVR`**
        - `TIMECON` — `real` / `1.00000000E+003 [fs]` — Time constant of the CSVR thermostat.
  - **`&PRINT`** ◆ — 轨迹/重启/收尾结构输出
    - **`&FINAL_STRUCTURE`** ◆ — 收尾结构（默认同时出 xyz 与 cif）
    - **`&RESTART`** ◆ — 重启文件（续算必需）
    - **`&TRAJECTORY`** ◆ — 轨迹文件（格式、单位、文件名）
- **`&VIBRATIONAL_ANALYSIS`**
  - `NPROC_REP` — `integer` / `1` — Specify the number of processors to be used per replica environment (for parallel runs).

## 附录：按名字索引

同一个名字常出现在多个段（例如 `EPS_SCF` 在 SCF、OUTER_SCF、LS_SCF 都有）。下表列出每个 ⭐ 名字出现在哪些段，便于判断「我改的是不是那个」。

| 参数名 | 出现段数 | 所在段 |
|---|---|---|
| `ABC` | 1 | `CELL` |
| `ACCURACY` | 1 | `TBLITE` |
| `ADDED_MOS` | 2 | `WANNIER90`, `SCF` |
| `ADJUST_SIZE` | 1 | `BECKE_CONSTRAINT` |
| `ADMM_TYPE` | 1 | `AUXILIARY_DENSITY_MATRIX_METHOD` |
| `ALGORITHM` | 2 | `DIAGONALIZATION`, `OT` |
| `ALPHA_BETA_GAMMA` | 1 | `CELL` |
| `ANGVEL_TOL` | 1 | `MD` |
| `ANGVEL_ZERO` | 1 | `MD` |
| `AO_EXPORT_TYPE` | 1 | `MO_KP` |
| `APPEND` | 1 | `STM` |
| `APPLY_DELTA_PULSE` | 1 | `REAL_TIME_PROPAGATION` |
| `ATOMIC_RADII` | 1 | `BECKE_CONSTRAINT` |
| `ATOMS` | 5 | `ATOM_GROUP`, `ACE`, `DEEPMD`, `MACE`, `NEQUIP` |
| `ATOMS_DEEPMD_TYPE` | 1 | `DEEPMD` |
| `ATOM_COEF` | 1 | `CONSTRAINT` |
| `ATOM_LIST` | 2 | `CONSTRAINT`, `SLAB_SAMPLING` |
| `AUTO_BASIS` | 1 | `DFT` |
| `AUTO_RMAX_SCALE` | 1 | `SPHERE_SAMPLING` |
| `AUTO_RMIN_SCALE` | 1 | `SPHERE_SAMPLING` |
| `AUTO_VDW_RADII_TABLE` | 1 | `SPHERE_SAMPLING` |
| `BASIS_SET` | 1 | `KIND` |
| `BASIS_SET_FILE_NAME` | 1 | `DFT` |
| `BETA` | 2 | `PAO_DESCRIPTOR`, `PAO_POTENTIAL` |
| `BIAS` | 1 | `STM` |
| `BOUNDARY_CONDITIONS` | 1 | `IMPLICIT` |
| `BOX2_FILE_NAME` | 1 | `MC` |
| `BSE_DIAG_METHOD` | 1 | `BSE` |
| `CARTESIAN` | 2 | `MO`, `TREXIO` |
| `CARTESIAN_OVERLAP` | 1 | `MO` |
| `CAVITY_CONFINE` | 1 | `BECKE_CONSTRAINT` |
| `CHARGE` | 1 | `DFT` |
| `CHECK_ATOMIC_CHARGES` | 1 | `XTB` |
| `COEFF` | 1 | `ATOM_GROUP` |
| `COEFFICIENTS` | 1 | `MO` |
| `COLORING_METHOD` | 1 | `KG_METHOD` |
| `COMPONENTS` | 1 | `PDOS` |
| `COMPONENTS_TO_FIX` | 1 | `FIXED_ATOMS` |
| `COMVEL_TOL` | 1 | `MD` |
| `CONN_FILE_NAME` | 1 | `TOPOLOGY` |
| `CONSTRAINT` | 1 | `CELL_OPT` |
| `CONSTRAINT_TYPE` | 1 | `ATOM_GROUP` |
| `CONVERGENCE` | 1 | `TDDFPT` |
| `COULOMB_INTERACTION` | 1 | `XTB` |
| `COULOMB_LR` | 1 | `XTB` |
| `CUBE_FILES` | 2 | `NTO_ANALYSIS`, `NTO_ANALYSIS` |
| `CUTOFF` | 1 | `MGRID` |
| `CUTOFF_RADIUS_RI` | 1 | `GW` |
| `CUTOFF_TYPE` | 1 | `BECKE_CONSTRAINT` |
| `C_OS` | 1 | `GW2X` |
| `C_SS` | 1 | `GW2X` |
| `DAMPING` | 1 | `FT` |
| `DEBUG_FULL_KPOINT_SYMMETRY` | 1 | `KPOINTS` |
| `DELTA_E` | 1 | `DOS` |
| `DELTA_PULSE_DIRECTION` | 1 | `REAL_TIME_PROPAGATION` |
| `DELTA_PULSE_SCALE` | 1 | `REAL_TIME_PROPAGATION` |
| `DENSITY_PROPAGATION` | 1 | `REAL_TIME_PROPAGATION` |
| `DETERM_COEFF` | 1 | `IMAGE_CHARGE` |
| `DIPOLE_FORM` | 1 | `DIPOLE_MOMENTS` |
| `DLAF_CHOLESKY_N_MIN` | 1 | `GLOBAL` |
| `DLAF_NEIGVEC_MIN` | 1 | `GLOBAL` |
| `DLB` | 1 | `MIXED_CDFT` |
| `DOT_PRODUCT_BLKSIZE` | 1 | `CANONICAL_GRADIENTS` |
| `DO_EWALD` | 2 | `XTB`, `STDA` |
| `DO_LANGEVIN` | 1 | `DEFINE_REGION` |
| `DO_LANGEVIN_DEFAULT` | 1 | `THERMAL_REGION` |
| `DO_NONBONDED` | 1 | `XTB` |
| `ELECTRONIC_TEMPERATURE` | 1 | `SMEAR` |
| `ENERGIES` | 2 | `MO`, `OT` |
| `ENERGY_CUTOFF_EMPTY` | 1 | `BSE` |
| `ENERGY_CUTOFF_OCC` | 1 | `BSE` |
| `ENERGY_UNIT` | 1 | `CURVE` |
| `ENERGY_ZERO` | 1 | `CURVE` |
| `ENSEMBLE` | 2 | `MC`, `MD` |
| `EOS_SHIFT` | 1 | `TDDFPT` |
| `EPSFIT` | 1 | `QS` |
| `EPSRHO0` | 1 | `QS` |
| `EPSSVD` | 1 | `QS` |
| `EPS_CANONICAL` | 1 | `CANONICAL_GRADIENTS` |
| `EPS_DEFAULT` | 1 | `QS` |
| `EPS_FILTER` | 5 | `RI`, `LS_SCF`, `XAS_TDP`, `RI`, `GW` |
| `EPS_GW2X` | 1 | `GW2X` |
| `EPS_ITER` | 1 | `REAL_TIME_PROPAGATION` |
| `EPS_JACOBI` | 1 | `DIAGONALIZATION` |
| `EPS_PAO` | 1 | `PAO` |
| `EPS_PGF_ORB` | 1 | `RI` |
| `EPS_PGF_XAS` | 1 | `XAS_TDP` |
| `EPS_SCF` | 3 | `LS_SCF`, `OUTER_SCF`, `SCF` |
| `EPS_SYMMETRY` | 1 | `KPOINTS` |
| `EPS_X` | 1 | `BSE` |
| `ERI_METHOD` | 1 | `INTEGRALS` |
| `ETA_LIST` | 1 | `BSE_SPECTRUM` |
| `EV_SHIFT` | 1 | `TDDFPT` |
| `EXCH_CORRECTION_FUNC` | 1 | `AUXILIARY_DENSITY_MATRIX_METHOD` |
| `EXCITATIONS` | 1 | `XAS_TDP` |
| `EXCLUDE_BANDS` | 1 | `WANNIER90` |
| `EXP_ACCURACY` | 1 | `REAL_TIME_PROPAGATION` |
| `EXTERNAL_DENSITY_FILE_NAME` | 1 | `SCF` |
| `EXTERNAL_PRESSURE` | 1 | `CELL_OPT` |
| `EXTRAPOLATION` | 1 | `QS` |
| `EXTRAPOLATION_ORDER` | 1 | `QS` |
| `EXT_POTENTIAL` | 1 | `IMAGE_CHARGE` |
| `E_COUPL` | 1 | `QMMM` |
| `E_MAX` | 1 | `PADE` |
| `E_MIN` | 1 | `PADE` |
| `E_STEP` | 1 | `PADE` |
| `FILENAME` | 1 | `TREXIO` |
| `FIT_E_MAX` | 1 | `PADE` |
| `FIT_E_MIN` | 1 | `PADE` |
| `FORCE_STATES` | 1 | `MIXED_CDFT` |
| `FRACTION` | 1 | `STDA` |
| `FRAGMENT_CONSTRAINT` | 1 | `ATOM_GROUP` |
| `FULL_KPOINT_GRID` | 1 | `TREXIO` |
| `FUNCTION` | 1 | `GENPOT` |
| `GAMMA` | 1 | `LANGEVIN` |
| `GAMMA_CENTERED` | 1 | `KPOINTS` |
| `GAUSSIAN_SHAPE` | 1 | `HIRSHFELD_CONSTRAINT` |
| `GFN_TYPE` | 1 | `XTB` |
| `GHOST` | 1 | `KIND` |
| `GP_SCALE` | 1 | `MACHINE_LEARNING` |
| `GRID` | 1 | `XAS_TDP` |
| `GROUP_SIZE` | 1 | `WF_CORRELATION` |
| `GTO_KIND` | 1 | `MO_MOLDEN` |
| `HOMO_LIST` | 2 | `MO_CUBES`, `MO_OPENPMD` |
| `HOST` | 1 | `DRIVER` |
| `IGNORE_CONVERGENCE_FAILURE` | 1 | `SCF` |
| `IMAGE_MATRIX_METHOD` | 1 | `IMAGE_CHARGE` |
| `INITIALIZATION_METHOD` | 1 | `MD` |
| `INITIAL_STEP` | 1 | `GOLD` |
| `INITIAL_WFN` | 1 | `REAL_TIME_PROPAGATION` |
| `INTEGER_TOTAL_CHARGE` | 1 | `RESP` |
| `INTERMOLECULAR` | 1 | `COLLECTIVE` |
| `INVERSION_SYMMETRY_ONLY` | 1 | `KPOINTS` |
| `JACOBIAN_FREQ` | 1 | `CDFT_OPT` |
| `KEEP_ANGLES` | 1 | `CELL_OPT` |
| `KEEP_SPACE_GROUP` | 2 | `CELL_OPT`, `GEO_OPT` |
| `KEEP_SYMMETRY` | 1 | `CELL_OPT` |
| `KEEP_VOLUME` | 1 | `CELL_OPT` |
| `KERNEL` | 1 | `TDDFPT` |
| `KPOINT` | 1 | `KPOINTS` |
| `KPOINTS` | 1 | `DOS` |
| `KPOINTS_SOURCE` | 1 | `WANNIER90` |
| `KP_NGROUPS` | 1 | `RI` |
| `KP_RI_MEMORY_ESTIMATE` | 1 | `PRINT` |
| `KP_RI_PROGRESS_BAR` | 1 | `PRINT` |
| `KP_USE_DELTA_P` | 1 | `RI` |
| `LAMBDA` | 1 | `MIXED_CDFT` |
| `LBIAS` | 1 | `MC` |
| `LEBEDEV_GRID` | 1 | `KIND` |
| `LENGTH` | 1 | `SLAB_SAMPLING` |
| `LINESEARCH` | 1 | `OT` |
| `LINPOT_REGULARIZATION_DELTA` | 1 | `PAO` |
| `LIST` | 3 | `FORCES`, `FIXED_ATOMS`, `DEFINE_REGION` |
| `LOWDIN` | 1 | `MIXED_CDFT` |
| `LRI_OVERLAP_MATRIX` | 1 | `LRIGPW` |
| `LSTOP` | 1 | `MC` |
| `MAGNETIZATION` | 1 | `KIND` |
| `MARK_GHOST` | 1 | `MO_MOLDEN` |
| `MATAGA_NISHIMOTO_CEXP` | 1 | `STDA` |
| `MATAGA_NISHIMOTO_XEXP` | 1 | `STDA` |
| `MAT_EXP` | 1 | `REAL_TIME_PROPAGATION` |
| `MAX_ALLOWED_STEP` | 1 | `2PNT` |
| `MAX_CONDITION_NUM` | 1 | `LRIGPW` |
| `MAX_CYCLES` | 1 | `PAO` |
| `MAX_DR` | 1 | `GEO_OPT` |
| `MAX_FILE_SIZE_MB` | 1 | `MO_CUBES` |
| `MAX_FORCE` | 2 | `RESCALE_FORCES`, `GEO_OPT` |
| `MAX_GW2X_ITER` | 1 | `GW2X` |
| `MAX_ITER` | 2 | `REAL_TIME_PROPAGATION`, `GEO_OPT` |
| `MAX_MEMORY` | 2 | `MEMORY`, `MEMORY` |
| `MAX_PAO` | 1 | `PAO` |
| `MAX_PARALLEL_COMM` | 1 | `CANONICAL_GRADIENTS` |
| `MAX_SCF` | 2 | `SCF`, `OUTER_SCF` |
| `MAX_STEPS` | 1 | `MD` |
| `MD` | 1 | `EACH` |
| `MEMORY_CUT` | 1 | `RI` |
| `MEMORY_PER_PROC` | 2 | `GW`, `BSE` |
| `METHOD` | 6 | `FORCE_EVAL`, `LINE_SEARCH`, `QS`, `TBLITE`, `MIXING`, `SMEAR` |
| `MINIMIZER` | 1 | `OT` |
| `MIN_AMPLITUDE` | 1 | `TDDFPT` |
| `MIXING` | 1 | `PAO` |
| `MIXING_TYPE` | 1 | `MIXED` |
| `MM_ATOM_LIST` | 1 | `IMAGE_CHARGE` |
| `MODEL_TYPE` | 1 | `NEQUIP` |
| `MO_INDEX_RANGE` | 1 | `MO` |
| `MP_GRID` | 1 | `WANNIER90` |
| `MULTIPLICITY` | 1 | `DFT` |
| `NGRIDS` | 1 | `MGRID` |
| `NGROUPS` | 1 | `MIXED` |
| `NHOMO` | 2 | `MO_CUBES`, `MO_OPENPMD` |
| `NLUMO` | 6 | `DOS`, `MO_CUBES`, `MO_MOLDEN`, `MO_OPENPMD`, `STM`, `TDDFPT` |
| `NPROC_REP` | 1 | `VIBRATIONAL_ANALYSIS` |
| `NSTATES` | 1 | `TDDFPT` |
| `NSTEP` | 1 | `MC` |
| `NT_HILLS` | 1 | `METADYN` |
| `NUM_EXC_EN` | 1 | `BSE_ITERAT` |
| `NUM_PRINT_EXC` | 1 | `BSE` |
| `NUM_PRINT_EXC_DESCR` | 1 | `BSE` |
| `NUM_TIME_FREQ_POINTS` | 1 | `GW` |
| `N_SEARCH` | 1 | `DONOR_STATES` |
| `OCCUPATION_NUMBERS` | 1 | `MO` |
| `OCCUPATION_PRECONDITIONER` | 1 | `OT` |
| `OPENPMD_CFG` | 1 | `MO_OPENPMD` |
| `OPENPMD_CFG_FILE` | 1 | `MO_OPENPMD` |
| `OPTIMIZER` | 3 | `OUTER_SCF`, `CELL_OPT`, `GEO_OPT` |
| `OPT_TYPE` | 1 | `OPTIMIZE_BAND` |
| `PAO_BASIS_SIZE` | 1 | `KIND` |
| `PARALLEL_BUILD` | 1 | `MIXED_CDFT` |
| `PARALLEL_GROUP_SIZE` | 1 | `KPOINTS` |
| `PARAM` | 1 | `TBLITE` |
| `PARAMETERS` | 1 | `GENPOT` |
| `PARAM_FILE_NAME` | 1 | `PARAMETER` |
| `PARAM_FILE_PATH` | 1 | `PARAMETER` |
| `PARM_FILE_NAME` | 1 | `FORCEFIELD` |
| `PERIODIC` | 3 | `POISSON`, `REAL_TIME_PROPAGATION`, `CELL` |
| `POISSON_SOLVER` | 1 | `POISSON` |
| `PORT` | 1 | `DRIVER` |
| `POTENTIAL` | 1 | `KIND` |
| `POTENTIAL_FILE_NAME` | 1 | `DFT` |
| `POT_FILE_NAME` | 3 | `ACE`, `MACE`, `NEQUIP` |
| `PRECONDITIONER` | 1 | `OT` |
| `PREFERRED_CHOLESKY_LIBRARY` | 1 | `GLOBAL` |
| `PREFERRED_DIAG_LIBRARY` | 1 | `GLOBAL` |
| `PRESSURE` | 1 | `BAROSTAT` |
| `PRESSURE_TOLERANCE` | 1 | `CELL_OPT` |
| `PRINT_LEVEL` | 2 | `GLOBAL`, `LBFGS` |
| `PRINT_PHASES` | 1 | `NAMD_PRINT` |
| `PROGRESSION_FACTOR` | 1 | `MGRID` |
| `PROJECT_NAME` | 1 | `GLOBAL` |
| `PSEUDO_CANONICAL` | 1 | `GW2X` |
| `QUADRATURE_POINTS` | 1 | `RI_RPA` |
| `RADIAL_GRID` | 1 | `KIND` |
| `RANGE` | 1 | `SLAB_SAMPLING` |
| `REFERENCE` | 1 | `DIPOLE_MOMENTS` |
| `REFERENCE_POINT` | 1 | `DIPOLE_MOMENTS` |
| `REF_ENERGY` | 1 | `STM` |
| `REF_MO_INDEX` | 1 | `PROJECTION_MO` |
| `REGULARIZATION_RI` | 1 | `GW` |
| `REL_CUTOFF` | 1 | `MGRID` |
| `RESTART` | 2 | `TDDFPT`, `MC` |
| `RESTART_IMAGE_MATRIX` | 1 | `IMAGE_CHARGE` |
| `RESTART_WRITE` | 1 | `LS_SCF` |
| `RESTRAIN_HEAVIES_STRENGTH` | 1 | `RESP` |
| `RESTRAIN_HEAVIES_TO_ZERO` | 1 | `RESP` |
| `REUSE_SCF_MOS` | 2 | `TREXIO`, `WANNIER90` |
| `RI_METRIC` | 2 | `RI`, `RI` |
| `RI_REGION` | 1 | `KERNEL` |
| `RKS_TRIPLETS` | 1 | `TDDFPT` |
| `RMAX` | 1 | `SPHERE_SAMPLING` |
| `RMAX_KIND` | 1 | `SPHERE_SAMPLING` |
| `RMIN` | 1 | `SPHERE_SAMPLING` |
| `RMIN_KIND` | 1 | `SPHERE_SAMPLING` |
| `RMS_DR` | 1 | `GEO_OPT` |
| `RMS_FORCE` | 1 | `GEO_OPT` |
| `ROTATION` | 1 | `OT` |
| `RSE` | 1 | `RI_RPA` |
| `RUN_TYPE` | 1 | `GLOBAL` |
| `SCALE` | 1 | `METAVAR` |
| `SCALE_RPA` | 1 | `RI_RPA` |
| `SCALE_S` | 1 | `WF_CORRELATION` |
| `SCALE_T` | 1 | `WF_CORRELATION` |
| `SCF_GUESS` | 1 | `SCF` |
| `SCHEME` | 1 | `KPOINTS` |
| `SCREENING` | 1 | `PAO_DESCRIPTOR` |
| `SCREEN_ON_INITIAL_P` | 1 | `SCREENING` |
| `SELF_CONSISTENCY` | 1 | `GW` |
| `SHAPE_FUNCTION` | 2 | `HIRSHFELD`, `HIRSHFELD_CONSTRAINT` |
| `SHG_LRI_INTEGRALS` | 1 | `LRIGPW` |
| `SIGMA` | 1 | `SMEAR` |
| `SORT_BASIS` | 1 | `DFT` |
| `SPIN_CONFIG` | 1 | `BSE` |
| `SPIN_ORBIT_COUPLING` | 1 | `XAS_TDP` |
| `START_TIME` | 1 | `FT` |
| `STEPS` | 1 | `MD` |
| `STRENGTH` | 2 | `CDFT`, `RESTRAINT` |
| `STRESS_TENSOR` | 1 | `FORCE_EVAL` |
| `STRIDE` | 3 | `MO_CUBES`, `MO_OPENPMD`, `STM` |
| `SUM_ON_ALL_REF` | 1 | `PROJECTION_MO` |
| `SUM_ON_ALL_TD` | 1 | `PROJECTION_MO` |
| `SURF_DIRECTION` | 1 | `SLAB_SAMPLING` |
| `SYMMETRY` | 2 | `KPOINTS`, `CELL` |
| `SYMMETRY_BACKEND` | 1 | `KPOINTS` |
| `SYMMETRY_REDUCTION_METHOD` | 1 | `KPOINTS` |
| `TARGET` | 2 | `CDFT`, `CONSTRAINT` |
| `TARGET_GROWTH` | 1 | `COLLECTIVE` |
| `TARGET_LIMIT` | 1 | `COLLECTIVE` |
| `TB3_INTERACTION` | 1 | `XTB` |
| `TDA` | 1 | `BSE` |
| `TD_MO_INDEX` | 1 | `PROJECTION_MO` |
| `TEMPERATURE` | 2 | `MD`, `DEFINE_REGION` |
| `TEMP_TOL` | 1 | `MD` |
| `THRESHOLD` | 1 | `FORCES` |
| `TH_TORB` | 1 | `STM` |
| `TIMECON` | 2 | `BAROSTAT`, `CSVR` |
| `TIMESTEP` | 1 | `MD` |
| `TNADD_METHOD` | 1 | `KG_METHOD` |
| `TRUST_RADIUS` | 2 | `BFGS`, `LBFGS` |
| `TYPE` | 3 | `GEO_OPT`, `LINE_SEARCH`, `THERMOSTAT` |
| `TYPE_OF_CONSTRAINT` | 1 | `CDFT` |
| `UKS` | 1 | `DFT` |
| `UNITS` | 1 | `KPOINTS` |
| `UNIX` | 1 | `DRIVER` |
| `USE_BLOCH_PHASES` | 1 | `WANNIER90` |
| `USE_HALOGEN_CORRECTION` | 1 | `XTB` |
| `USE_MODEL_HESSIAN` | 1 | `BFGS` |
| `USE_REPEAT_METHOD` | 1 | `RESP` |
| `VALIDATE_REUSE_SCF_MOS` | 1 | `WANNIER90` |
| `VARIABLES` | 1 | `GENPOT` |
| `VERBOSE` | 1 | `KPOINTS` |
| `VIRIAL` | 1 | `BAROSTAT` |
| `WALLTIME` | 1 | `GLOBAL` |
| `WANNIER_FUNCTIONS` | 1 | `WANNIER90` |
| `WANTED_PROJ_GRADIENT` | 1 | `LBFGS` |
| `WANTED_REL_F_ERROR` | 1 | `LBFGS` |
| `WAVEFUNCTIONS` | 1 | `KPOINTS` |
| `WFN_OVERLAP` | 1 | `MIXED_CDFT` |
| `WFN_RESTART_FILE_NAME` | 2 | `DFT`, `TDDFPT` |
| `WIDTH` | 2 | `BROADEN`, `IMAGE_CHARGE` |
| `WRITE_CELL` | 1 | `MO_MOLDEN` |
| `WRITE_CUBE` | 1 | `MO_CUBES` |
| `WRITE_PSEUDO` | 1 | `MO_MOLDEN` |
| `WW` | 1 | `METADYN` |
| `XC_DERIV` | 1 | `XC_GRID` |
| `XPS_ONLY` | 1 | `GW2X` |

## 生成

```bash
python tools/make_user_params.py          # 重新生成
python tools/make_user_params.py --check  # 只校验是否最新
python tools/make_user_params.py --stats  # 只看口径统计
```
