/* Conservative suggestions only; the user can correct the product before saving. */
(function(root){
  function productName(title){const text=title.trim(),withoutVerb=text.replace(/^(?:acheter|buy|purchase)\s+/i,'');if(withoutVerb===text)return text;return withoutVerb.replace(/^(?:(?:du|des|de la|some|the)\s+|de l[’']\s*)/i,'').trim();}
  const api={productName};root.TaskShopping=api;if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(globalThis);
