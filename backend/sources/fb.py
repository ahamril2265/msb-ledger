import os
from firebird.driver import connect, driver_config
driver_config.fb_client_library.value = os.environ.get('MSB_FBCLIENT', r'E:\MSB\_work\firebird3\fbclient.dll')
# Firebird's factory-default login unless set otherwise
def db(path): return connect(f'localhost:{path}', user=os.environ.get('MSB_FB_USER', 'SYSDBA'), password=os.environ.get('MSB_FB_PASSWORD', 'masterkey'))
