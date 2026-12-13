         86896440 function calls (77829122 primitive calls) in 18.993 seconds

   Ordered by: cumulative time
   List reduced from 63 to 25 due to restriction <25>

   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
        1    0.232    0.232   18.993   18.993 benchmark_observation_adapter.py:18(measure)
     6501    0.750    0.000   17.050    0.003 restricted_view_adapter.py:79(step)
     6501    0.728    0.000    9.734    0.001 player_observation.py:59(step)
8515632/1866646    4.437    0.000    8.932    0.000 copy.py:119(deepcopy)
  1125150    0.934    0.000    8.304    0.000 player_observation.py:33(feature)
603380/411218    0.522    0.000    6.465    0.000 copy.py:192(_deepcopy_list)
475043/231252    0.903    0.000    6.145    0.000 copy.py:218(_deepcopy_dict)
   920279    0.250    0.000    4.532    0.000 restricted_view_adapter.py:33(observed)
2902658/920279    1.583    0.000    2.532    0.000 player_observation.py:20(finite_json)
 20851960    1.950    0.000    1.950    0.000 {method 'get' of 'dict' objects}
 20911187    1.447    0.000    1.447    0.000 {built-in method builtins.isinstance}
     6501    0.015    0.000    1.155    0.000 __init__.py:183(dumps)
     6501    0.009    0.000    1.137    0.000 encoder.py:183(encode)
     6501    1.123    0.000    1.123    0.000 encoder.py:205(iterencode)
   100789    0.299    0.000    0.829    0.000 restricted_view_adapter.py:37(own_queue)
  1420117    0.435    0.000    0.717    0.000 restricted_view_adapter.py:21(number)
 11116718    0.701    0.000    0.701    0.000 {built-in method builtins.id}
  1078423    0.402    0.000    0.565    0.000 copy.py:232(_keep_alive)
   727099    0.371    0.000    0.526    0.000 restricted_view_adapter.py:15(integer)
   197867    0.161    0.000    0.522    0.000 restricted_view_adapter.py:27(numeric_array)
     6503    0.009    0.000    0.497    0.000 __init__.py:299(loads)
     6503    0.009    0.000    0.468    0.000 decoder.py:340(decode)
     6503    0.450    0.000    0.450    0.000 decoder.py:351(raw_decode)
  7437209    0.362    0.000    0.362    0.000 copy.py:173(_deepcopy_atomic)
   926780    0.194    0.000    0.316    0.000 player_observation.py:14(frame_id)
