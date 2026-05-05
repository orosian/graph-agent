"""Standard software development flow graph template.

Flow: clarify -> develop -> unit_test -> e2e_test -> acceptance
With conditional loops back to develop on test failures.
"""

from graphagent.core.models import AtomicNode, Edge, EdgeCondition, Graph

SOFTWARE_DEVELOPMENT_GRAPH = Graph(
    id="software_development",
    name="软件开发流程",
    description="标准软件开发流程：需求澄清 → 开发 → 单元测试 → E2E测试 → 验收",
    entry_node="clarify",
    nodes=[
        AtomicNode(
            id="clarify",
            name="需求澄清",
            executor="llm",
            prompt="澄清需求中的模糊点",
        ),
        AtomicNode(
            id="develop",
            name="开发",
            executor="claude_code",
            prompt="实现功能: {task}",
            metadata={"require_approval": True, "high_risk_actions": ["file_write", "git_commit"]},
        ),
        AtomicNode(
            id="unit_test",
            name="单元测试",
            executor="test_agent",
            prompt="运行单元测试: {test_cmd}",
        ),
        AtomicNode(
            id="fix_from_unit",
            name="修复(单元)",
            executor="claude_code",
            prompt="修复单元测试失败: {feedback}",
        ),
        AtomicNode(
            id="e2e_test",
            name="E2E测试",
            executor="e2e_agent",
            prompt="运行E2E测试: {e2e_cmd}",
        ),
        AtomicNode(
            id="fix_from_e2e",
            name="修复(E2E)",
            executor="claude_code",
            prompt="修复E2E测试失败: {feedback}",
        ),
        AtomicNode(
            id="acceptance",
            name="验收",
            executor="verification",
            prompt="验收标准: {criteria}",
            metadata={"require_approval": True},
        ),
    ],
    edges=[
        Edge(source="clarify", target="develop"),
        Edge(source="develop", target="unit_test"),
        # unit_test: pass -> e2e_test, fail -> fix_from_unit
        Edge(
            source="unit_test",
            target="e2e_test",
            condition=EdgeCondition(
                field="test_passed",
                operator="eq",
                value=True,
                target="e2e_test",
            ),
        ),
        Edge(
            source="unit_test",
            target="fix_from_unit",
            condition=EdgeCondition(
                field="test_passed",
                operator="eq",
                value=False,
                target="fix_from_unit",
            ),
        ),
        # fix_from_unit -> develop (retry loop)
        Edge(source="fix_from_unit", target="develop"),
        # e2e_test: pass -> acceptance, fail -> fix_from_e2e
        Edge(
            source="e2e_test",
            target="acceptance",
            condition=EdgeCondition(
                field="test_passed",
                operator="eq",
                value=True,
                target="acceptance",
            ),
        ),
        Edge(
            source="e2e_test",
            target="fix_from_e2e",
            condition=EdgeCondition(
                field="test_passed",
                operator="eq",
                value=False,
                target="fix_from_e2e",
            ),
        ),
        # fix_from_e2e -> develop (retry loop)
        Edge(source="fix_from_e2e", target="develop"),
        # acceptance -> END
        Edge(source="acceptance", target="__end__"),
    ],
)
