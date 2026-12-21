#!/usr/bin/env python3
import unittest
from unittest.mock import Mock, patch
import resilience_validation_support as gate


class ResilienceGateTests(unittest.TestCase):
    def test_exact_row_count_rejects_extra_rows(self):
        stack = Mock()
        stack.sql.return_value = '2'
        with patch.object(gate, 'wait'):
            with self.assertRaisesRegex(RuntimeError, 'unexpected row count'):
                gate.verify(stack, [('grid', {}, b'')], 'probe')

    def test_new_subscription_requires_new_event(self):
        stack = Mock()
        stack.compose.return_value = gate.SUBSCRIBED
        with patch.object(gate, 'wait', side_effect=lambda label, f, seconds: self.assertFalse(f())):
            gate.new_subscription(stack, 1)

    def test_recovery_starts_only_failed_dependencies(self):
        stack = Mock()
        stack.project = 'vatiolens-test-resilience-unit'
        stack.d = ['docker']
        stack.ids.return_value = []
        stack.run.return_value = b''
        rows = [('grid', {}, b''), ('inverter', {}, b'')]
        stack.sql.return_value = '1'
        with patch.object(gate, 'security'), patch.object(gate, 'wait'), \
             patch.object(gate, 'new_subscription'), patch.object(gate, 'send_batch', side_effect=lambda stack, n: list(rows)), \
             patch.object(gate, 'count_events', return_value=0), patch.object(gate, 'verify') as verify, \
             patch.object(gate, 'fingerprint', return_value=('a', 'b')), patch.object(gate, 'check_replays'):
            gate.run(stack)
        commands = [c.args for c in stack.compose.call_args_list]
        self.assertEqual(commands, [('stop','--timeout','15','timescaledb'), ('start','timescaledb'),
                                    ('stop','--timeout','15','mosquitto'), ('start','mosquitto'),
                                    ('stop','--timeout','15','ingestor'), ('stop','--timeout','15','mosquitto'),
                                    ('start','mosquitto'), ('start','ingestor')])
        self.assertEqual(len(verify.call_args.args[1]), 8)




    def test_public_runner_rejects_non_disposable_project(self):
        stack = Mock()
        stack.project = 'vatiolens-production'
        with self.assertRaisesRegex(RuntimeError, 'dedicated resilience'):
            gate.run(stack)
        stack.own.assert_not_called()
        stack.bootstrap.assert_not_called()
        stack.compose.assert_not_called()

    def test_public_runner_rejects_existing_project(self):
        stack = Mock()
        stack.project = 'vatiolens-test-resilience-unit'
        stack.ids.return_value = ['existing']
        with self.assertRaisesRegex(RuntimeError, 'fresh disposable project'):
            gate.run(stack)
        stack.bootstrap.assert_not_called()
        stack.compose.assert_not_called()


if __name__ == '__main__':
    unittest.main()
