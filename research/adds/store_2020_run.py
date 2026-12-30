import sys,types,numpy as np; S="/lab"; sys.path.insert(0,S+"/val"); import store_2020 as s
s.before=lambda *a: (np.array([],dtype="<U10"),np.array([],dtype=np.int32),np.zeros((0,4),np.int32))
s.weekly(S+"/raw20","",sys.argv[1],"2020-01-01","2021-05-21",f"{S}/st20_{sys.argv[1]}")
