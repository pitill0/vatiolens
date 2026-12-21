import importlib.metadata as m, os, runpy, socket, sys
assert m.version('playwright') == '1.57.0'
assert os.readlink('/proc/self/ns/net') != os.environ['HOST_NETNS']
assert {n for _,n in socket.if_nameindex()} in ({'lo'}, {'lo','sit0'})
print('PLAYWRIGHT_VERSION='+m.version('playwright'), flush=True)
# The unchanged harness independently verifies interface flags and namespace.
sys.argv=['/harness/capture.py','/binary/vatiolens-web','/output/screenshots']
runpy.run_path(sys.argv[0],run_name='__main__')
