"""
Tests for the analyst, the architect's refusals and the size helpers.
"""
import pytest
import json
from unittest.mock import patch, MagicMock

from core.analyst import AnalystAgent
from core.architect import ArchitectAgent, flatten_children, estimate_states_for_spec
from core.models import LogicSpec


# ============== AnalystAgent LLM Parsing Tests ==============

class TestAnalystAgentParsing:
    """Tests for AnalystAgent.analyze."""

    def test_analyze_llm_parse_failure_is_an_error(self):
        """A prompt that is not understood must not turn into a guessed spec."""
        
        agent = AnalystAgent(model_name="test")
        with pytest.raises(ValueError, match="could not understand"):
            agent.analyze("pattern that will fail LLM parse")

    def test_analyze_llm_returns_none_is_an_error(self):
        """A prompt that is not understood is refused."""
        
        agent = AnalystAgent(model_name="test")
        with pytest.raises(ValueError, match="could not understand"):
            agent.analyze("pattern with no LLM response")

    def test_analyze_local_composite_parse_and(self):
        """Test local composite parsing for AND operations."""
        agent = AnalystAgent(model_name="test")
        spec = agent.analyze("strings that start with 'a' and end with 'b'")
        
        assert spec.logic_type == "AND"
        assert len(spec.children) >= 2

    def test_analyze_local_composite_parse_or(self):
        """Test local composite parsing for OR operations."""
        agent = AnalystAgent(model_name="test")
        spec = agent.analyze("strings that start with 'a' or end with 'b'")
        
        assert spec.logic_type == "OR"
        assert len(spec.children) >= 2

    def test_analyze_range_query(self):
        """Test range query parsing: count of X between A and B."""
        agent = AnalystAgent(model_name="test")
        spec = agent.analyze("count of 1 between 2 and 4")
        
        assert spec.logic_type == "AND"
        assert len(spec.children) == 2
        # Should have MIN_COUNT and MAX_COUNT
        logic_types = [c.logic_type for c in spec.children]
        assert "MIN_COUNT" in logic_types
        assert "MAX_COUNT" in logic_types


# ============== Helper Function Tests ==============

class TestAgentHelperFunctions:
    """Tests for the architect's helper functions."""

    def test_flatten_children_no_children(self):
        """Test flatten_children with no children returns empty list."""
        spec = LogicSpec(logic_type="CONTAINS", target="1")
        result = flatten_children(spec)
        assert result == []

    def test_flatten_children_nested_same_operator(self):
        """Test flatten_children flattens nested same operators."""
        child1 = LogicSpec(logic_type="AND", target="a")
        child2 = LogicSpec(logic_type="AND", target="b")
        parent = LogicSpec(logic_type="AND", children=[child1, child2])
        
        result = flatten_children(parent)
        assert len(result) == 2

    def test_estimate_states_for_spec_and(self):
        """Test estimate_states_for_spec for AND composite."""
        child1 = LogicSpec(logic_type="CONTAINS", target="1")
        child2 = LogicSpec(logic_type="STARTS_WITH", target="0")
        spec = LogicSpec(logic_type="AND", children=[child1, child2])
        
        result = estimate_states_for_spec(spec)
        assert result >= 1

    def test_estimate_states_for_spec_not(self):
        """Test estimate_states_for_spec for NOT."""
        child = LogicSpec(logic_type="CONTAINS", target="1")
        spec = LogicSpec(logic_type="NOT", children=[child])
        
        result = estimate_states_for_spec(spec)
        assert result >= 2

    def test_estimate_states_for_spec_starts_with(self):
        """Test estimate_states_for_spec for STARTS_WITH."""
        spec = LogicSpec(logic_type="STARTS_WITH", target="abc")
        result = estimate_states_for_spec(spec)
        # Should be len(pattern) + 1
        assert result == len("abc") + 1

    def test_estimate_states_for_spec_divisible_by(self):
        """Test estimate_states_for_spec for DIVISIBLE_BY."""
        spec = LogicSpec(logic_type="DIVISIBLE_BY", target="5")
        result = estimate_states_for_spec(spec)
        assert result == 5

    def test_estimate_states_for_spec_no_consecutive(self):
        """Test estimate_states_for_spec for NO_CONSECUTIVE."""
        spec = LogicSpec(logic_type="NO_CONSECUTIVE", target="1")
        result = estimate_states_for_spec(spec)
        assert result == 3


# ============== ArchitectAgent Refusal Tests ==============

class TestArchitectAgentRefusals:
    """Tests for conditions the architect cannot build."""

    def test_design_raises_on_llm_failure(self):
        """A type with no builder is an error, not an empty-language DFA."""
        
        agent = ArchitectAgent(model_name="test")
        spec = LogicSpec(logic_type="UNKNOWN_TYPE", target="test")
        
        with pytest.raises(ValueError, match="Unsupported"):
            agent.design(spec)
