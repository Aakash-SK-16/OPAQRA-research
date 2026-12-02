import os
import subprocess
import unittest
from unittest.mock import Mock, patch
import launch as m

class Tests(unittest.TestCase):
    def test_occupied_port(self):
        with self.assertRaisesRegex(m.LaunchError,'monitor:8200'):
            m.preflight_ports(False,lambda p:p==8200)
    def test_optional_legacy_ports(self):
        m.preflight_ports(False,lambda p:p==8300)
        with self.assertRaisesRegex(m.LaunchError,'execution:8300'):
            m.preflight_ports(True,lambda p:p==8300)
    @patch.object(m.importlib.metadata,'version',return_value='0.6.3')
    def test_compose_environment(self,version):
        env=m.env_for_compose()
        self.assertEqual(env['OPAQRA_OLLAMA_VERSION'],'0.6.3')
        self.assertEqual(env['OPAQRA_UID'],str(os.getuid()))
        self.assertEqual(env['OPAQRA_GID'],str(os.getgid()))
    @patch.object(m,'run',side_effect=['','id1\n','id2\n'])
    def test_existing_containers(self,run):
        m.existing_compose(m.STAGE,('hr','payroll'),{})
        self.assertEqual([c.args[0][-2:] for c in run.call_args_list], [['config','--quiet'],['-q','hr'],['-q','payroll']])
    @patch.object(m,'run',side_effect=['',''])
    def test_missing_container(self,run):
        with self.assertRaisesRegex(m.LaunchError,'existing container'):
            m.existing_compose(m.STAGE,('hr',),{})
    @patch.object(m,'get_json',return_value={'models':[{'name':'qwen3:4b'}]})
    def test_model_ready(self,get): self.assertTrue(m.model_ready())
    @patch.object(m,'get_json',return_value={'models':[{'name':'other'}]})
    def test_model_missing(self,get): self.assertFalse(m.model_ready())
    def test_child_exit(self):
        child=Mock();child.poll.return_value=1
        with self.assertRaisesRegex(m.LaunchError,'exited'):
            m.wait_ready('test',lambda: True,{'monitor':child},seconds=1)
    @patch.object(m.os,'killpg')
    def test_shutdown_owned_only(self,kill):
        sup=m.Supervisor({}); running=Mock(pid=321); running.poll.return_value=None
        stopped=Mock(pid=654); stopped.poll.return_value=0
        sup.children={'running':running,'stopped':stopped}; sup.stop()
        kill.assert_called_once_with(321,m.signal.SIGTERM)
    @patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],1,stdout='secret',stderr='secret'))
    def test_diagnostic_no_child_output(self,run):
        with self.assertRaises(m.LaunchError) as cm: m.run(['docker','info'],{})
        self.assertNotIn('secret',str(cm.exception))
    @patch.object(m,'get_json',return_value={'performance':{}})
    def test_readiness_route(self,get):
        self.assertTrue(m.api_ready(8200,'/api/benchmark','performance'))
        self.assertFalse(m.api_ready(8200,'/api/benchmark','other'))

if __name__=='__main__': unittest.main(verbosity=2)
