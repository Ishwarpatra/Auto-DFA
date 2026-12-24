"""
Tests for DFAGeneratorSystem initialization.
"""

from unittest.mock import patch
from main import DFAGeneratorSystem


class TestDFAGeneratorSystemInitialization:
    """Tests for DFAGeneratorSystem initialization."""

    def test_default_initialization(self):
        """Test default initialization parameters."""
        with patch('main.AnalystAgent') as mock_analyst, \
             patch('main.ArchitectAgent') as mock_architect, \
             patch('main.DFARepairEngine') as mock_repair, \
             patch('main.DeterministicValidator') as mock_validator:
            
            system = DFAGeneratorSystem()
            
            assert system.max_retries == 3
            assert system.max_product_states == 2000  # Default
            
            mock_analyst.assert_called_once()
            mock_architect.assert_called_once()
            mock_repair.assert_called_once()
            mock_validator.assert_called_once()

    def test_custom_initialization(self):
        """Test custom initialization parameters."""
        with patch('main.AnalystAgent') as mock_analyst, \
             patch('main.ArchitectAgent') as mock_architect, \
             patch('main.DFARepairEngine') as mock_repair, \
             patch('main.DeterministicValidator'):
            
            system = DFAGeneratorSystem(model_name="custom-model", max_product_states=5000)
            
            assert system.max_product_states == 5000
            
            mock_analyst.assert_called_once_with("custom-model")
            mock_architect.assert_called_once_with("custom-model", max_product_states=5000)
