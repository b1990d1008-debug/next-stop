// 整天日历一次导出；网页只发起系统打开，不能判断用户最终是否保存。
(() => {
  "use strict";

  function problem(context) {
    if (context.busy || context.recordingTrip) return "行程还在处理中，请稍后再添加日历。";
    if (context.readonly) return "请先将攻略排成自己的行程，再添加到日历。";
    if (!context.itinerary || !Array.isArray(context.itinerary.stops) || !context.itinerary.stops.length ||
        typeof context.userId !== "string" || !context.userId.trim() ||
        typeof context.sessionId !== "string" || !context.sessionId.trim()) {
      return "请先排好自己的行程，再添加到日历。";
    }
    if (typeof context.isCurrent === "function" && !context.isCurrent()) {
      return "行程已变化或仍在处理中，请回到当前行程再试。";
    }
    return "";
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function notice(context, message) {
    const host = context.hintElement;
    if (!host) return null;
    const text = element("p", message, "calendar-status");
    text.setAttribute("role", "status");
    host.replaceChildren(text);
    host.hidden = false;
    return host;
  }

  function failure(context, error) {
    const message = "这次没能打开日历文件，请稍后再点一次；还不能确认是否已保存。";
    notice(context, message);
    if (typeof context.onError === "function") context.onError(error);
    return {status: "error", message};
  }

  function calendarURL(context, download) {
    const url = `/api/calendar/${encodeURIComponent(context.userId)}/${encodeURIComponent(context.sessionId)}.ics`;
    return download ? `${url}?dl=1` : url;
  }

  function help(context, host, ios) {
    if (!host) return;
    const details = element("details", "", "calendar-help");
    details.append(element("summary", ios ? "没出现系统添加界面？" : "怎样把文件加入日历？"));
    details.append(element("p", "一个文件包含整天安排，每站是一条日程。系统若提供批量添加选项，请确认添加全部日程；网页无法得知是否保存。"));
    details.append(element("p", ios
      ? "不同 iOS 和浏览器版本的处理方式可能不同，也可能只下载文件。请用 Safari 打开本页；下载后可在浏览器下载记录或“文件”App 中查看 .ics 文件，再查看系统提供的打开或分享选项。部分版本可能没有交给日历的入口。"
      : "下载后用支持 .ics 导入的日历应用打开文件，并确认整天日程。各设备的打开方式和确认界面可能不同。"));
    details.append(element("p", "如果手机不能导入，可自行把文件交给支持 .ics 的电脑日历。能否同步到手机取决于你的日历账户设置。重复导入可能出现重复日程，重试前请先检查日历。"));
    const download = element("button", "下载整天日历文件", "ghost calendar-download");
    download.type = "button";
    download.addEventListener("click", () => {
      try {
        const reason = problem(context);
        if (reason) { notice(context, reason); return; }
        // 帮助里的下载也是用户主动点击；不定时重试、不打开新标签。
        const status = host.querySelector(".calendar-status");
        if (status) status.textContent = "已发起整天日历文件下载。打开文件后请在日历应用中确认添加全部日程；网页无法确认是否保存。";
        location.assign(calendarURL(context, true));
      } catch (error) {
        failure(context, error);
      }
    });
    details.append(download);
    host.append(details);
  }

  function start(context = {}) {
    try {
      const reason = problem(context);
      if (reason) {
        notice(context, reason);
        return {status: "blocked", message: reason};
      }
      const ua = navigator.userAgent || "";
      if (/MicroMessenger/i.test(ua)) {
        const message = "微信内可能无法打开日历文件。请用右上角菜单在浏览器打开本页；iPhone 请使用 Safari，再点“整天加入日历”。仍需在系统界面确认，网页不会自动保存。";
        notice(context, message);
        return {status: "wechat", message};
      }
      // iPad 使用桌面网站时可能呈现 Mac UA，触点用于识别这种情况。
      const ios = /iPhone|iPad|iPod/i.test(ua) ||
        (navigator.platform === "MacIntel" && Number(navigator.maxTouchPoints) > 1);
      const mode = ios ? "inline" : "download";
      const message = ios
        ? "已发起整天日历导入。请在系统界面确认添加全部日程，网页无法确认是否保存。"
        : "已发起整天日历文件下载。打开文件后请在日历应用中确认添加全部日程；网页无法确认是否保存。";
      const host = notice(context, message);
      help(context, host, ios);
      // 保留点击的用户手势：这里必须同步导航，不先 fetch 或等待其它请求。
      location.assign(calendarURL(context, !ios));
      return {status: "opened", mode, message};
    } catch (error) {
      return failure(context, error);
    }
  }

  window.TGCalendar = {start};
})();
