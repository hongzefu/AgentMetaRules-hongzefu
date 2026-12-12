# Codex 非交互调用的实时视图过滤器（rules/39.md「给用户看」）。用法：
#   tail -n +1 -F "<调用目录>/events.jsonl" | jq -R -r --unbuffered -f "<规则根>/templates/codex_live_view.jq"
# 续改轮把 events.jsonl 换成 events.r<n>.jsonl。只做显示，不参与核验与采信。
def clean: gsub("[\u0000-\u0008\u000b-\u001f\u007f-\u009f]"; "");
def c(n; s): "\u001b[" + n + "m" + (s | clean) + "\u001b[0m";
def short: (if test("^/bin/(ba)?sh -lc [\"']") then sub("^/bin/(ba)?sh -lc [\"']"; "") | sub("[\"']$"; "") else . end)
  | (split("\n")[0] // "") | if length > 110 then .[0:110] + " …" else . end;
fromjson?
| .type as $t
| if $t == "turn.failed" then c("31"; "✗ 本轮失败  " + (.error.message // ""))
  elif $t == "error" then c("31"; "✗ 错误  " + (.message // ""))
  elif $t == "turn.completed" then c("2"; "— 本轮结束（是否采信以 CODEX_CALL 判定行为准）")
  else .item | select(. != null)
  | if .type == "agent_message" and $t == "item.completed" then "\n" + c("1;36"; "● Codex  ") + (.text | clean) + "\n"
    elif .type == "command_execution" and $t == "item.started" then c("2"; "  $ " + (.command | short))
    elif .type == "command_execution" and $t == "item.completed" and .exit_code != 0 then c("31"; "    ✗ 退出码 \(.exit_code)")
    elif .type == "file_change" and $t == "item.completed" then c("33"; "  ✎ 改文件  " + ([.changes[] | "\(.path | split("/") | .[-2:] | join("/")) (\(.kind))"] | join(", ")))
    elif .type == "error" and $t == "item.completed" then c("33"; "  ⚠ " + (.message // ""))
    elif .type == "todo_list" then c("32"; ([.items[] | "  " + (if .completed then "☑ " else "☐ " end) + .text] | join("\n")))
    else empty end
  end
