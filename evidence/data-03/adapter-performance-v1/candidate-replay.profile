         63201213 function calls (57717750 primitive calls) in 14.157 seconds

   Ordered by: cumulative time
   List reduced from 64 to 25 due to restriction <25>

   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
        1    0.227    0.227   14.157   14.157 benchmark_observation_adapter.py:18(measure)
     6501    0.683    0.000   12.252    0.002 restricted_view_adapter.py:80(step)
     6501    0.723    0.000    9.547    0.001 player_observation.py:59(step)
  1125150    0.941    0.000    8.333    0.000 player_observation.py:33(feature)
4235786/939866    2.209    0.000    4.464    0.000 copy.py:119(deepcopy)
301692/205611    0.264    0.000    3.245    0.000 copy.py:192(_deepcopy_list)
231252/122169    0.448    0.000    3.043    0.000 copy.py:218(_deepcopy_dict)
2902658/920279    1.576    0.000    2.528    0.000 player_observation.py:20(finite_json)
 20911187    1.425    0.000    1.425    0.000 {built-in method builtins.isinstance}
 13219048    1.250    0.000    1.250    0.000 {method 'get' of 'dict' objects}
     6501    0.014    0.000    1.129    0.000 __init__.py:183(dumps)
     6501    0.009    0.000    1.112    0.000 encoder.py:183(encode)
     6501    1.099    0.000    1.099    0.000 encoder.py:205(iterencode)
   100789    0.293    0.000    0.808    0.000 restricted_view_adapter.py:38(own_queue)
  1420117    0.401    0.000    0.663    0.000 restricted_view_adapter.py:20(number)
   197867    0.151    0.000    0.494    0.000 restricted_view_adapter.py:26(numeric_array)
     6503    0.009    0.000    0.492    0.000 __init__.py:299(loads)
   727099    0.339    0.000    0.481    0.000 restricted_view_adapter.py:14(integer)
     6503    0.009    0.000    0.463    0.000 decoder.py:340(decode)
     6503    0.445    0.000    0.445    0.000 decoder.py:351(raw_decode)
  5530337    0.357    0.000    0.357    0.000 {built-in method builtins.id}
   926780    0.194    0.000    0.315    0.000 player_observation.py:14(frame_id)
   532944    0.207    0.000    0.288    0.000 copy.py:232(_keep_alive)
  3471252    0.191    0.000    0.191    0.000 {built-in method math.isfinite}
  3702842    0.182    0.000    0.182    0.000 copy.py:173(_deepcopy_atomic)
