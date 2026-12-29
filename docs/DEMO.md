# A reproducible four-domain demo

Use the [quick start](../README.md#quick-start) to populate a new workspace. For a manual recording use another empty workspace so earlier runs cannot influence the initial order. Import files directly from the archive after extraction. Treat all sample Python files as input data.

## 1. Run one reviewed workflow

In **Workflows**, import the four input files in [01_Recovery](../examples/01_Recovery). Leave out GOALS.txt. Choose **Studio 15 · Local experience**, keep **Review local recovery suggestions** enabled and open **Planner and verification settings**. Keep combined recovery skills enabled. Leave model splitting, extra Python drafting and the research override off or empty.

```text
Analyze sales.csv
Debug cost.py
Research reimbursement in returns.md
Verify invoice bill.txt
Then prepare a summary email from all checked results
```

Paste the following in **Python arithmetic tests**. Each row gives two inputs followed by the expected output.

```json
[[2,3,5],[8,2,10],[-1,7,6],[5,0,5]]
```

Select **Build plan**. Check the four filenames and every flagged action. Approve the reviewed plan and wait for **9 of 9 steps checked**. Keep the draft unsent.

| Source | Expected evidence |
| --- | --- |
| sales.csv | qty has one missing value, three numbers and a mean of 20 |
| cost.py | The corrected arithmetic behaves as x + y for the four supplied examples |
| returns.md | “Refund requests must arrive within 14 days.” on line 2 |
| bill.txt | SALE-026 with total PKR 1575.00 |
| Combined output | A summary draft after the four input and four verification steps |

[Planner screenshot](assets/setup.png) · [Completed workflow](assets/workflow.png) · [Execution graph](assets/graph.png)

## 2. Show a correct stop

In **Agent workspace** import [wrong.txt](../examples/02_Stop/wrong.txt), enter `Verify invoice wrong.txt` and select **Discover resources**. The declared 1,700.00 conflicts with 1,500.00 plus 75.00. Studio should request clarification before approval. The remaining three negative examples test inconsistent row widths, conflicting Python outputs and a missing research passage. Follow [their goals](../examples/02_Stop/GOALS.txt).

![Studio asks for clarification when the invoice total is inconsistent](assets/stop.png)

## 3. Demonstrate a change in choice

The automated demo does the following in a new temporary workspace. To observe the exact counts before adding workflow history, follow [the four learning folders](../examples/START_HERE.txt) and then these steps in the same workspace.

1. Run `Analyze layout0.csv` through `Analyze layout7.csv` from [Learn](../verification/studio131/Learn) one by one. The first five use UTF-16. The final three use UTF-32.
2. Import `rank131.md` and enter `Research policy in rank131.md`. Inspect method checks. After approval, expand **Source and checks**. Look for Data science in `shared` and UTF-16 as `previous_first` with UTF-32 selected. This shows transfer and a change in order in this fixture.
3. Enter `Research handbook in rank131.md`. Inspect **Check each repair step**. The broad query can report `withheld` because the local comparison treats “policy” as a generic word. The specific query should show `same view` for the control, a failed check without UTF-32 and `required_here` set to true.
4. Find the cited line below. Repeating a query on the same source does not create a new distinct training file.

![Research result with a citation to rank131.md, line 1](assets/citation.png)

![Five active rankers, each with seven training and two validation inputs](assets/learning.png)

The trace can show six training records at prediction time, while the dashboard later shows seven. The new result has entered the dataset. A 2/2 validation count is a small demonstration. A method probe that failed during search is different from a terminal audit failure.
