v {xschem version=3.4.7 file_version=1.2
* sky130-temp-por POR signal-path cold-start testbench (issue #614, DR-011).
*
* The as-drawn bias_core -> por_comparator -> por_output_chain signal path on
* the shared IBIAS node, started from a physical 0 V cold start, for the
* DR-003 operating-temperature and supply row check at the range endpoints.
*
* Wiring: the shared-IBIAS assembly of
* sim/por-bias-ok-early-assert/testbench/tb_bias_ok_early_assert.sch (issue
* #495), re-used unchanged -- the same three cells, the same instance names
* (XBIAS, XDUT, XCHAIN) and the same net-label connections. bias_core is the
* unmodified design/bias_core.sym: no offset source is drawn here and none is
* spliced into a derived copy, so the netlist is the zero-offset path.
*
* Stimulus: the DR-009 cold-start ramp of
* sim/bias-core-startup/testbench/tb_bias_core_startup.sch (issues #19, #605),
* not the early-assert bench's behavioural up-then-down sweep. V1 is a PWL
* ramp 0 V -> 'vsup' over 'tramp', then held flat to 'tstop'. All three are
* .params the corner runner (vsup) or the manifest deck.params block (tramp,
* tstop) sets, so one schematic serves the whole matrix.
*
* Deliberately NOT in this schematic (the corner runner injects them):
*   - the .lib model corner include, .temp
*   - the numeric supply value: 'vsup' is a .param the runner sets
*   - the .control analysis/measurement block (`tran ... uic`)
*   - every .option (deck.options in experiment.json) and every .save line
}
G {}
K {}
V {}
S {}
E {}
T {POR signal-path cold-start testbench -- transient from a 0 V cold start.
bias_core (XBIAS) drives IBIAS / VREF / BIAS_OK; por_comparator (XDUT) and
por_output_chain (XCHAIN) share the IBIAS node. V1 ramps 0 -> 'vsup' over
'tramp' and holds to 'tstop'; the corner runner injects the corner, .temp,
the options and the tran analysis. Connectivity is by net label, no wires.} 100 -700 0 0 0.4 0.4 {}
C {devices/vsource.sym} 200 -200 0 0 {name=V1 value="PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')" savecurrent=true}
C {devices/lab_pin.sym} 200 -230 0 0 {name=v1p lab=VDD}
C {devices/lab_pin.sym} 200 -170 0 0 {name=v1m lab=0}
C {design/por_comparator.sym} 700 -200 0 0 {name=XDUT}
C {devices/lab_pin.sym} 600 -240 0 0 {name=dutvdd lab=VDD}
C {devices/lab_pin.sym} 600 -220 0 0 {name=dutvss lab=0}
C {devices/lab_pin.sym} 600 -200 0 0 {name=dutibias lab=IBIAS}
C {devices/lab_pin.sym} 600 -180 0 0 {name=dutvref lab=VREF}
C {devices/lab_pin.sym} 600 -160 0 0 {name=dutbok lab=BIAS_OK}
C {devices/lab_pin.sym} 800 -200 0 0 {name=dutporraw lab=POR_RAW}
C {design/por_output_chain.sym} 1000 300 0 0 {name=XCHAIN}
C {devices/lab_pin.sym} 900 270 0 0 {name=chvdd lab=VDD}
C {devices/lab_pin.sym} 900 290 0 0 {name=chvss lab=0}
C {devices/lab_pin.sym} 900 310 0 0 {name=chibias lab=IBIAS}
C {devices/lab_pin.sym} 900 330 0 0 {name=chporraw lab=POR_RAW}
C {devices/lab_pin.sym} 1100 300 0 0 {name=chresetn lab=RESETn}
C {design/bias_core.sym} 400 300 0 0 {name=XBIAS}
C {devices/lab_pin.sym} 300 280 0 0 {name=bcvdd lab=VDD}
C {devices/lab_pin.sym} 300 320 0 0 {name=bcvss lab=0}
C {devices/lab_pin.sym} 500 280 0 0 {name=bcibias lab=IBIAS}
C {devices/lab_pin.sym} 500 300 0 0 {name=bcvref lab=VREF}
C {devices/lab_pin.sym} 500 320 0 0 {name=bcbok lab=BIAS_OK}
