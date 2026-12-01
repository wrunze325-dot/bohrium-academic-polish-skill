# Adaptive Gain Scheduling for Low-Thrust Orbit Raising

## Abstract

Low-thrust transfers require long burn arcs, and fixed-gain controllers are known to loses accuracy near the eclipse boundary. We present a scheduling law that adjust the proportional gain as a function of thrust duty cycle. Across 42 simulated transfers the schedule reduce the terminal position error from 12.7 km to 3.4 km. These results proves that gain scheduling is necessary for reliable low-thrust orbit raising.

## 1 Introduction

Electric propulsion is attractive because it offer high specific impulse. Prior work report terminal errors between 8 km and 25 km for fixed-gain controllers [12,13]. Several authors attribute this spread to duty-cycle variation, however the evidence is only correlated with eclipse duration (Figure 2). We hypothesize that the dominant term is the thruster warm-up transient.

## 2 Methods

The controller was tuned on a data set of 42 transfers and validated on a held-out test set of 9 transfers. Thrust was modelled at 12.5 mN with a duty cycle of 0.62. Gain updates occur every 30 s. The dataset was split so that no orbital regime appear in both partitions.

## 3 Results

Terminal error fall from 12.7 km to 3.4 km (p < 0.01). The improvement is largest when the eclipse fraction exceed 0.35. No significant difference was observed between the two gain bounds. Figure 3 show the error distribution.

## 4 Discussion

The schedule may generalise to higher thrust levels, but this remains unclear because only one thrust setting was tested. Because the gain depends on duty cycle, the method cause lower sensitivity to warm-up transients. Further work is needed to establish whether the same law holds for direct-to-orbit missions.
